"""
Data layer: CSV -> DuckDB -> DatasetProfile. Profiles contain schema and
statistics rather than full rows. Bounded analytical tool results are also
sent to the configured LLM by the investigator; these may contain values.

THE GENERALITY CONTRACT: this must work on any uploaded CSV — a support
-ticket log, a student gradebook, a subscription-churn export — with zero
hardcoded column names anywhere in this file or anything that calls it. The
only domain knowledge baked in is the *shape* of a column, never its name:
a DATE/TIMESTAMP column is always the time axis; highly unique integer
columns are treated as identifiers; repeated integer columns can be useful
dimensions; other numeric columns are measures; and text columns are
dimensions unless they are nearly unique. These decisions use only data
type and value-shape statistics, never header vocabulary.

See `classify_column` below for the exact rule and tests/test_data.py for
it running against five genuinely different sample datasets — that test is
the actual evidence this generalizes, not just an assertion in a comment.
It caught a real bug during development: a repeated foreign key
(`customer_id` across many orders) was initially misclassified as a
numeric measure, which would have let the agent try to compute
`AVG(customer_id)` — meaningless. See docs/architecture.md for the story.

Known limitation, stated rather than hidden: a highly unique integer column
can be either an identifier or a real measurement, and values alone cannot
always distinguish those cases. The profile exposes the classification so
the user or planner can choose an appropriate column when that ambiguity
matters.

File is organized in four sections: SQL safety (pure), classification
(pure), ingestion (I/O), profiling (I/O). The two pure sections have zero
third-party imports on purpose, so the actual "does this generalize" logic
is unit-testable with nothing but the standard library.
"""

from __future__ import annotations

import re
import hashlib
from threading import RLock
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel, Field

# ============================================================================
# SQL safety (pure — no imports from this project, no duckdb)
# ============================================================================


def quote_ident(identifier: str) -> str:
    """Double-quote a SQL identifier, escaping embedded double quotes.

    DuckDB (like standard SQL) treats a double-quoted string as a column/
    table *reference*, never as executable SQL — a header like
    `foo"; DROP TABLE x; --` becomes a (legally weird but harmless) column
    named exactly that, not a second statement. Every column/table name
    that touches an f-string anywhere in this codebase goes through this
    function first.
    """
    return '"' + identifier.replace('"', '""') + '"'


def safe_table_name(dataset_id: str) -> str:
    """Derive a DuckDB table name from a server-generated dataset id.
    dataset_id is always a uuid4 hex string WE generate at upload time —
    never user-supplied text — so this is formatting, not the security
    boundary itself. Sanitized defensively anyway."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", dataset_id)
    return f"dataset_{cleaned}"


# ============================================================================
# Classification (pure — no imports from this project, no duckdb)
# ============================================================================

ColumnRole = Literal["numeric_measure", "categorical_dimension", "datetime", "identifier"]
Granularity = Literal["daily", "weekly", "monthly", "yearly", "irregular"]

INTEGER_DUCKDB_TYPES = {
    "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT",
    "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT",
}
NUMERIC_DUCKDB_TYPES = INTEGER_DUCKDB_TYPES | {"FLOAT", "DOUBLE", "DECIMAL", "REAL"}
DATETIME_DUCKDB_TYPES = {"DATE", "TIMESTAMP", "TIMESTAMP WITH TIME ZONE", "TIME"}


def classify_column(name: str, base_type: str, unique_ratio: float) -> ColumnRole:
    """Map (column name, DuckDB base type, fraction of unique values) to a
    semantic role. See the module docstring for the full rule and why."""
    base_type = base_type.strip().upper()

    if base_type in DATETIME_DUCKDB_TYPES:
        return "datetime"

    if base_type in NUMERIC_DUCKDB_TYPES:
        # Numeric shape is the only schema signal: highly unique integers are
        # identifiers; repeated integers can be useful dimensions; all other
        # numeric columns are measures. Header vocabulary is never required.
        if base_type in INTEGER_DUCKDB_TYPES and unique_ratio > 0.95:
            return "identifier"
        if base_type in INTEGER_DUCKDB_TYPES and unique_ratio < 0.5:
            return "categorical_dimension"
        return "numeric_measure"

    # Text columns need to be nearly unique before treating them as IDs;
    # small datasets commonly have legitimate categories with high ratios.
    return "identifier" if unique_ratio > 0.95 else "categorical_dimension"


def granularity_from_median_gap_days(median_gap_days: float | None) -> Granularity:
    """Median gap between consecutive distinct dates -> a human label."""
    if median_gap_days is None:
        return "irregular"
    gap = float(median_gap_days)
    if gap <= 1.5:
        return "daily"
    if 5 <= gap <= 9:
        return "weekly"
    if 27 <= gap <= 32:
        return "monthly"
    if 350 <= gap <= 380:
        return "yearly"
    return "irregular"


# ============================================================================
# Ingestion (I/O — CSV into DuckDB)
# ============================================================================


class IngestionError(Exception):
    """Raised when a file can't be loaded as tabular data, or an unknown
    dataset_id is referenced."""


class DatasetStore:
    """Owns one DuckDB connection and tracks which table backs which
    dataset_id. A single process-wide connection on a file (not
    `:memory:`, so loaded datasets survive a server restart) is enough for
    a v1 portfolio project."""

    def __init__(self, db_path: str = ":memory:"):
        self.con = duckdb.connect(db_path, config={"threads": "1", "memory_limit": "128MB"})
        self.lock = RLock()
        self._tables: dict[str, dict] = {}  # dataset_id -> {table_name, source_filename}
        self.con.execute("CREATE TABLE IF NOT EXISTS _dataset_catalog (dataset_id VARCHAR PRIMARY KEY, table_name VARCHAR, source_filename VARCHAR)")
        self.con.execute("CREATE TABLE IF NOT EXISTS _dataset_fingerprints (dataset_id VARCHAR PRIMARY KEY, fingerprint VARCHAR)")
        for dataset_id, table, filename in self.con.execute("SELECT * FROM _dataset_catalog").fetchall():
            self._tables[dataset_id] = {"table_name": table, "source_filename": filename}

    def load_csv(self, dataset_id: str, file_path: str | Path, *, source_filename: str | None = None) -> str:
        """Load a CSV into DuckDB, registered under dataset_id. Returns the
        DuckDB table name. Raises IngestionError on a missing file, wrong
        extension, unparseable CSV, or a header-only file with zero rows."""
        file_path = Path(file_path)
        if not file_path.exists():
            raise IngestionError(f"No such file: {file_path}")
        if file_path.suffix.lower() != ".csv":
            raise IngestionError(f"Unsupported file type '{file_path.suffix}' — CSV only.")

        table_name = safe_table_name(dataset_id)
        try:
            # SAMPLE_SIZE=-1: scan every row for type inference, not just a
            # prefix — slower on huge files, far less likely to misdetect a
            # column from its first 1000 rows and choke three million in.
            self.con.execute(
                f"CREATE OR REPLACE TABLE {quote_ident(table_name)} AS "
                f"SELECT * FROM read_csv_auto(?, SAMPLE_SIZE=-1)",
                [str(file_path)],
            )
        except duckdb.Error as exc:
            raise IngestionError(f"DuckDB could not parse this file as CSV: {exc}") from exc

        row_count = self.con.execute(f"SELECT COUNT(*) FROM {quote_ident(table_name)}").fetchone()[0]
        if row_count == 0:
            self.con.execute(f"DROP TABLE {quote_ident(table_name)}")
            raise IngestionError("The uploaded file has a header row but no data rows.")

        self._tables[dataset_id] = {"table_name": table_name, "source_filename": source_filename or file_path.name}
        self.con.execute("INSERT OR REPLACE INTO _dataset_catalog VALUES (?, ?, ?)",
                         [dataset_id, table_name, source_filename or file_path.name])
        fingerprint = hashlib.sha256(file_path.read_bytes()).hexdigest()
        self.con.execute("INSERT OR REPLACE INTO _dataset_fingerprints VALUES (?, ?)", [dataset_id, fingerprint])
        return table_name

    def remove(self, dataset_id: str) -> None:
        with self.lock:
            table = self.table_for(dataset_id)
            self.con.execute(f"DROP TABLE {quote_ident(table)}")
            self.con.execute("DELETE FROM _dataset_catalog WHERE dataset_id = ?", [dataset_id])
            self.con.execute("DELETE FROM _dataset_fingerprints WHERE dataset_id = ?", [dataset_id])
            self._tables.pop(dataset_id, None)

    def table_for(self, dataset_id: str) -> str:
        try:
            return self._tables[dataset_id]["table_name"]
        except KeyError as exc:
            raise IngestionError(f"Unknown dataset_id: {dataset_id}") from exc

    def source_filename_for(self, dataset_id: str) -> str:
        try:
            return self._tables[dataset_id]["source_filename"]
        except KeyError as exc:
            raise IngestionError(f"Unknown dataset_id: {dataset_id}") from exc

    def known_dataset_ids(self) -> list[str]:
        return list(self._tables.keys())

    def fingerprint_for(self, dataset_id: str) -> str:
        with self.lock:
            row = self.con.execute("SELECT fingerprint FROM _dataset_fingerprints WHERE dataset_id = ?", [dataset_id]).fetchone()
        return row[0] if row else dataset_id  # Older immutable uploads remain scoped to their ID.


# ============================================================================
# Profiling (I/O — the DatasetProfile every LLM call is built from)
# ============================================================================


class TopValue(BaseModel):
    value: str
    count: int
    frequency: float


class NumericStats(BaseModel):
    min: float
    max: float
    mean: float
    median: float
    std: float
    p25: float
    p75: float


class DatetimeStats(BaseModel):
    min_date: str
    max_date: str
    inferred_granularity: Granularity


class ColumnProfile(BaseModel):
    name: str
    duckdb_type: str
    role: ColumnRole
    null_percentage: float = Field(ge=0, le=100)
    unique_count: int
    unique_ratio: float = Field(ge=0, le=1)
    nonfinite_count: int = 0
    numeric_stats: NumericStats | None = None
    top_values: list[TopValue] | None = None
    datetime_stats: DatetimeStats | None = None


class DatasetProfile(BaseModel):
    dataset_id: str
    source_filename: str
    row_count: int
    sampled: bool = False
    columns: list[ColumnProfile]

    def column(self, name: str) -> ColumnProfile | None:
        return next((c for c in self.columns if c.name == name), None)

    def columns_by_role(self, role: ColumnRole) -> list[ColumnProfile]:
        return [c for c in self.columns if c.role == role]

    def to_llm_json(self) -> dict:
        """Compact form sent to the LLM — still zero raw rows."""
        return self.model_dump(exclude_none=True)


def build_profile(
    store: DatasetStore, dataset_id: str, *, sample_rows_threshold: int = 200_000, top_n_categorical: int = 10
) -> DatasetProfile:
    """Profile every column of an already-loaded dataset. Every identifier
    substituted into an f-string here comes from DuckDB's own
    information_schema (already through DuckDB's CSV header parsing) and is
    re-quoted with quote_ident — never taken from user-typed text."""
    table_name = store.table_for(dataset_id)
    source_filename = store.source_filename_for(dataset_id)
    table = quote_ident(table_name)
    con = store.con

    row_count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    sampled = row_count > sample_rows_threshold
    stats_source = (
        f"(SELECT * FROM {table} USING SAMPLE {sample_rows_threshold} ROWS) AS sampled_rows" if sampled else table
    )

    schema_rows = con.execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
        [table_name],
    ).fetchall()

    columns = [
        _profile_column(con, stats_source, column_name, duckdb_type,
                        min(row_count, sample_rows_threshold) if sampled else row_count, top_n_categorical)
        for column_name, duckdb_type in schema_rows
    ]
    return DatasetProfile(
        dataset_id=dataset_id, source_filename=source_filename, row_count=row_count, sampled=sampled, columns=columns
    )


def _profile_column(con, stats_source: str, column_name: str, duckdb_type: str, row_count: int, top_n: int) -> ColumnProfile:
    q = quote_ident(column_name)
    base_type = duckdb_type.split("(")[0].strip().upper()  # "DECIMAL(10,2)" -> "DECIMAL"

    null_count, unique_count = con.execute(
        f"SELECT COUNT(*) FILTER (WHERE {q} IS NULL), COUNT(DISTINCT {q}) FROM {stats_source}"
    ).fetchone()
    total = max(row_count, 1)
    role = classify_column(column_name, base_type, unique_count / total)

    nonfinite_count = 0
    if base_type in NUMERIC_DUCKDB_TYPES:
        nonfinite_count = con.execute(f"SELECT COUNT(*) FROM {stats_source} WHERE {q} IS NOT NULL AND NOT ISFINITE({q})").fetchone()[0]
    numeric_stats = top_values = datetime_stats = None
    if role == "numeric_measure":
        numeric_stats = _numeric_stats(con, stats_source, q)
    elif role in ("categorical_dimension", "identifier"):
        top_values = _top_values(con, stats_source, q, top_n, total)
    elif role == "datetime":
        datetime_stats = _datetime_stats(con, stats_source, q)

    return ColumnProfile(
        name=column_name, duckdb_type=duckdb_type, role=role,
        null_percentage=round(100.0 * null_count / total, 2),
        unique_count=unique_count, unique_ratio=round(unique_count / total, 4), nonfinite_count=nonfinite_count,
        numeric_stats=numeric_stats, top_values=top_values, datetime_stats=datetime_stats,
    )


def _numeric_stats(con, stats_source: str, q: str) -> NumericStats | None:
    row = con.execute(
        f"""SELECT MIN({q}), MAX({q}), AVG({q}), MEDIAN({q}), STDDEV_POP({q}),
                   QUANTILE_CONT({q}, 0.25), QUANTILE_CONT({q}, 0.75)
            FROM {stats_source} WHERE {q} IS NOT NULL AND ISFINITE({q})"""
    ).fetchone()
    if row is None or row[0] is None:
        return None  # every value in the column is NULL
    mn, mx, mean, median, std, p25, p75 = row
    return NumericStats(
        min=float(mn), max=float(mx), mean=float(mean), median=float(median),
        std=float(std) if std is not None else 0.0, p25=float(p25), p75=float(p75),
    )


def _top_values(con, stats_source: str, q: str, top_n: int, total: int) -> list[TopValue]:
    rows = con.execute(
        f"""SELECT {q}::VARCHAR AS v, COUNT(*) AS c FROM {stats_source}
            WHERE {q} IS NOT NULL GROUP BY {q} ORDER BY c DESC LIMIT {int(top_n)}"""
    ).fetchall()
    return [TopValue(value=v, count=c, frequency=round(c / max(total, 1), 4)) for v, c in rows]


def _datetime_stats(con, stats_source: str, q: str) -> DatetimeStats:
    mn, mx = con.execute(f"SELECT MIN({q}), MAX({q}) FROM {stats_source} WHERE {q} IS NOT NULL").fetchone()
    if mn is None or mx is None:
        return DatetimeStats(min_date="", max_date="", inferred_granularity="irregular")

    median_gap = con.execute(
        f"""WITH ordered AS (SELECT DISTINCT {q} AS d FROM {stats_source} WHERE {q} IS NOT NULL),
                 gaps AS (SELECT DATE_DIFF('day', LAG(d) OVER (ORDER BY d), d) AS gap_days FROM ordered)
            SELECT MEDIAN(gap_days) FROM gaps WHERE gap_days IS NOT NULL"""
    ).fetchone()[0]
    return DatetimeStats(min_date=str(mn), max_date=str(mx), inferred_granularity=granularity_from_median_gap_days(median_gap))
