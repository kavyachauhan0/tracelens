"""
Tests for the tools layer (app/tools.py), including the guardrail
properties: bad input must fail cleanly and never crash or damage data.
Uses real sample_data/*.csv through DuckDB.
"""

from pathlib import Path

import pytest

from app.config import Settings
from app.data import DatasetStore
from app.tools import ToolContext, ToolError, build_default_registry, validate_readonly_sql

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture
def context(tmp_path):
    store = DatasetStore(":memory:")
    store.load_csv("ecom", SAMPLE_DIR / "ecommerce_orders.csv")
    return ToolContext(store=store, settings=Settings(_env_file=None, plot_dir=tmp_path / "plots"))


@pytest.fixture
def registry():
    return build_default_registry()


# --------------------------------------------------------------------------
# SQL guardrails
# --------------------------------------------------------------------------

@pytest.mark.parametrize("sql", ["SELECT * FROM t", "WITH x AS (SELECT 1) SELECT * FROM x",
                                "SELECT \"DELETE\", 'DROP' AS label FROM t"])
def test_accepts_read_only_sql(sql):
    validate_readonly_sql(sql)


@pytest.mark.parametrize("sql", [
    "DROP TABLE t",
    "SELECT 1; DROP TABLE t",                               # multi-statement
    "SELECT * FROM read_csv_auto('/etc/passwd')",           # filesystem read disguised as a SELECT
])
def test_rejects_dangerous_sql(sql):
    with pytest.raises(ToolError):
        validate_readonly_sql(sql)


def test_injection_attempt_fails_cleanly_and_data_survives(registry, context):
    result = registry.invoke("run_sql", {"dataset_id": "ecom", "query": 'SELECT 1; DROP TABLE "dataset_ecom"'}, context=context)
    assert not result.success
    assert context.store.con.execute('SELECT COUNT(*) FROM "dataset_ecom"').fetchone()[0] == 600


def test_run_sql_returns_rows(registry, context):
    result = registry.invoke("run_sql", {"dataset_id": "ecom", "query": 'SELECT * FROM "dataset_ecom" LIMIT 5'}, context=context)
    assert result.success and len(result.data["rows"]) == 5


def test_unknown_column_in_sql_is_a_failed_result_not_a_crash(registry, context):
    result = registry.invoke("run_sql", {"dataset_id": "ecom", "query": 'SELECT nope FROM "dataset_ecom"'}, context=context)
    assert not result.success


# --------------------------------------------------------------------------
# The three analyses, the plot, and inspect_dataset
# --------------------------------------------------------------------------

def test_compare_groups(registry, context):
    result = registry.invoke(
        "run_analysis",
        {"tool_name": "compare_groups", "parameters": {"dataset_id": "ecom", "metric_col": "total_amount", "group_col": "region"}},
        context=context,
    )
    assert result.success and len(result.data["groups"]) > 0


def test_calculate_correlation(registry, context):
    result = registry.invoke(
        "run_analysis",
        {"tool_name": "calculate_correlation", "parameters": {"dataset_id": "ecom", "col_x": "quantity", "col_y": "total_amount"}},
        context=context,
    )
    assert result.success and -1 <= result.data["pearson_r"] <= 1


def test_detect_anomalies(registry, context):
    result = registry.invoke(
        "run_analysis", {"tool_name": "detect_anomalies", "parameters": {"dataset_id": "ecom", "col": "total_amount"}}, context=context
    )
    assert result.success and result.data["anomaly_count"] >= 0


def test_generate_plot_creates_a_png(registry, context):
    result = registry.invoke("generate_plot", {"dataset_id": "ecom", "x": "region", "y": "total_amount", "kind": "bar"}, context=context)
    assert result.success and Path(result.data["path"]).exists()


def test_inspect_dataset_returns_profile(registry, context):
    result = registry.invoke("inspect_dataset", {"dataset_id": "ecom"}, context=context)
    assert result.success and "columns" in result.data


# --------------------------------------------------------------------------
# Registry + "never crashes on bad input" guardrails
# --------------------------------------------------------------------------

def test_default_registry_preserves_tools_and_adds_python_and_describe(registry):
    assert set(registry.names()) == {"inspect_dataset", "describe_data", "run_sql", "run_python", "run_analysis", "generate_plot", "bounded_analysis"}


def test_unknown_tool_fails_cleanly(registry, context):
    assert not registry.invoke("not_a_real_tool", {}, context=context).success


def test_nonexistent_column_in_analysis_fails_cleanly(registry, context):
    result = registry.invoke(
        "run_analysis",
        {"tool_name": "compare_groups", "parameters": {"dataset_id": "ecom", "metric_col": "made_up", "group_col": "region"}},
        context=context,
    )
    assert not result.success


def test_malformed_parameters_fail_cleanly(registry, context):
    assert not registry.invoke("run_sql", {"dataset_id": 12345, "query": None}, context=context).success


def test_unknown_dataset_id_fails_cleanly_across_every_tool(registry, context):
    for tool_name, params in [
        ("inspect_dataset", {"dataset_id": "ghost"}),
        ("run_sql", {"dataset_id": "ghost", "query": "SELECT 1"}),
        ("run_analysis", {"tool_name": "detect_anomalies", "parameters": {"dataset_id": "ghost", "col": "x"}}),
        ("generate_plot", {"dataset_id": "ghost", "x": "a", "y": "b"}),
    ]:
        assert not registry.invoke(tool_name, params, context=context).success, tool_name
