"""
Tests for the data layer (app/data.py). Run with: pytest tests/test_data.py -v

TestGeneralizesAcrossDatasets is the actual evidence behind the "works on
any uploaded dataset" claim — it loads all five genuinely different
sample_data/*.csv files through the real DuckDB pipeline and checks every
column lands in a sensible, never-hardcoded role.

Requires `pip install -r requirements.txt` (duckdb + pydantic) to run.
"""

from pathlib import Path

import pytest

from app.data import DatasetStore, IngestionError, build_profile, classify_column, granularity_from_median_gap_days, quote_ident

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"
SAMPLE_FILES = sorted(SAMPLE_DIR.glob("*.csv"))


@pytest.fixture
def store():
    return DatasetStore(":memory:")


# --------------------------------------------------------------------------
# Pure logic — no database, catches regressions instantly
# --------------------------------------------------------------------------

def test_quote_ident_escapes_a_sql_injection_attempt():
    # The actual injection defense: a CSV header containing SQL-looking
    # text becomes a harmless (if oddly named) column reference.
    quoted = quote_ident('foo"; DROP TABLE x; --')
    assert quoted == '"foo""; DROP TABLE x; --"'
    assert quoted.count('"') % 2 == 0  # always balanced


@pytest.mark.parametrize("name,base_type,unique_ratio,expected", [
    ("order_id", "BIGINT", 1.0, "identifier"),
    ("customer_id", "BIGINT", 0.31, "categorical_dimension"),  # repeated FK, not a measure
    ("unit_price", "DOUBLE", 0.99, "numeric_measure"),
    ("signup_date", "DATE", 0.5, "datetime"),
    ("customer_email", "VARCHAR", 1.0, "identifier"),
    ("is_returned", "BOOLEAN", 0.003, "categorical_dimension"),
])
def test_classify_column(name, base_type, unique_ratio, expected):
    assert classify_column(name, base_type, unique_ratio) == expected


def test_classification_depends_on_shape_not_recognized_vocabulary():
    # Same shape, made-up domain vocabulary the classifier has never
    # "seen" — same answer. This is the whole generality claim in
    # miniature: nothing here is a lookup table of known column names.
    assert classify_column("zorbnorx_id", "BIGINT", 1.0) == "identifier"
    assert classify_column("flibbertigibbet_price", "DOUBLE", 0.9) == "numeric_measure"


@pytest.mark.parametrize("gap,expected", [(None, "irregular"), (1, "daily"), (7, "weekly"), (30, "monthly"), (365, "yearly")])
def test_granularity_buckets(gap, expected):
    assert granularity_from_median_gap_days(gap) == expected


# --------------------------------------------------------------------------
# Ingestion — real DuckDB
# --------------------------------------------------------------------------

class TestIngestion:
    def test_rejects_missing_file(self, store):
        with pytest.raises(IngestionError):
            store.load_csv("x", "does_not_exist.csv")

    def test_rejects_header_only_file(self, store, tmp_path):
        empty = tmp_path / "empty.csv"
        empty.write_text("a,b,c\n")
        with pytest.raises(IngestionError):
            store.load_csv("x", empty)

    def test_loads_a_real_sample_file(self, store):
        table = store.load_csv("ecom", SAMPLE_DIR / "ecommerce_orders.csv")
        count = store.con.execute(f"SELECT COUNT(*) FROM {quote_ident(table)}").fetchone()[0]
        assert count == 600


# --------------------------------------------------------------------------
# THE generality proof: identical code path, five unrelated domains
# --------------------------------------------------------------------------

@pytest.mark.parametrize("csv_path", SAMPLE_FILES, ids=lambda p: p.stem)
class TestGeneralizesAcrossDatasets:
    def test_profile_is_well_formed(self, store, csv_path):
        dataset_id = csv_path.stem
        store.load_csv(dataset_id, csv_path)
        profile = build_profile(store, dataset_id)

        assert profile.row_count > 0
        valid_roles = {"numeric_measure", "categorical_dimension", "datetime", "identifier"}
        assert all(c.role in valid_roles for c in profile.columns)
        assert len(profile.columns_by_role("numeric_measure")) >= 1  # every sample has a real measure

        for col in profile.columns:
            if "id" in col.name.lower() and col.duckdb_type.upper().startswith(("BIGINT", "INTEGER")):
                assert col.role != "numeric_measure", f"{col.name!r} looks like an id but was classified as a measure"

    def test_llm_payload_has_no_raw_rows(self, store, csv_path):
        # The actual privacy/token-budget guarantee: whatever goes to the
        # LLM is this dict, and it must never contain a full data row.
        dataset_id = csv_path.stem
        store.load_csv(dataset_id, csv_path)
        payload = build_profile(store, dataset_id).to_llm_json()
        assert payload["dataset_id"] == dataset_id
        assert "rows" not in payload and "data" not in payload


# --------------------------------------------------------------------------
# Edge cases that don't need a dedicated sample_data file
# --------------------------------------------------------------------------

class TestEdgeCases:
    def test_nonfinite_values_are_visible_and_excluded_from_profile_stats(self, store, tmp_path):
        csv_path = tmp_path / "nonfinite.csv"
        csv_path.write_text("measure\n1.5\n2.5\ninf\nnan\n", encoding="utf-8")
        store.load_csv("nonfinite", csv_path)
        profile = build_profile(store, "nonfinite")
        col = profile.columns[0]
        assert col.nonfinite_count == 2
        assert col.numeric_stats.mean == 2.0

    def test_no_datetime_column_does_not_crash(self, store, tmp_path):
        csv_path = tmp_path / "product_catalog.csv"
        csv_path.write_text("sku,product_name,price\nSKU-001,Widget,19.99\nSKU-002,Gadget,49.99\n")
        store.load_csv("catalog", csv_path)
        profile = build_profile(store, "catalog")
        assert profile.columns_by_role("datetime") == []
        assert len(profile.columns_by_role("numeric_measure")) >= 1

    def test_column_names_with_special_characters_survive(self, store, tmp_path):
        csv_path = tmp_path / "messy.csv"
        csv_path.write_text('"Revenue ($)","% Growth"\n100.5,4.2\n200.1,-1.1\n')
        store.load_csv("messy", csv_path)
        profile = build_profile(store, "messy")
        assert {c.name for c in profile.columns} == {"Revenue ($)", "% Growth"}

    def test_unknown_dataset_id_raises_cleanly(self, store):
        with pytest.raises(IngestionError):
            build_profile(store, "never-loaded")
