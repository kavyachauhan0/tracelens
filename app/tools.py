"""
The validated tool registry: the boundary between "LLM decides
what to do" and "Python actually does it". The agent never calls a tool
function directly; it always goes through ToolRegistry.invoke(), which
validates parameters against a Pydantic schema before any tool-specific
code runs, and never lets a tool's exception propagate and crash the loop
(Tool.invoke's broad except is deliberate — a single tool failure must
become a failed observation the agent can replan around, not a crash).
"""

import logging
import json
import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, Literal

import duckdb
import matplotlib
import numpy as np
import sqlparse
from pydantic import BaseModel, ValidationError, model_validator
from scipy import stats as scipy_stats
matplotlib.use("Agg")  # headless, no display needed
import matplotlib.pyplot as plt

from app.config import Settings
from app.data import DatasetProfile, DatasetStore, build_profile, quote_ident

logger = logging.getLogger(__name__)


# ============================================================================
# Registry
# ============================================================================


class ToolError(Exception):
    """Raised by a tool for an EXPECTED, user-actionable failure (bad
    column name, disallowed SQL, unknown dataset_id) — the message goes
    straight to the LLM so it can react next iteration."""


class ToolResult(BaseModel):
    tool_name: str
    success: bool
    summary: str  # short, LLM-facing description of what happened
    data: Any = None
    truncated: bool = False


@dataclass
class ToolContext:
    """Everything a tool needs that isn't one of its own parameters — the
    shared DatasetStore, config, and a per-dataset profile cache (so
    several tool calls against the same dataset don't re-profile every
    time). Constructed once per investigation by the agent loop."""

    store: DatasetStore
    settings: Settings
    _profile_cache: dict[str, DatasetProfile] = field(default_factory=dict)
    allowed_dataset_ids: list[str] = field(default_factory=list)

    def get_profile(self, dataset_id: str) -> DatasetProfile:
        if self.allowed_dataset_ids and dataset_id not in self.allowed_dataset_ids:
            raise ToolError("Dataset is outside this investigation's scope.")
        if dataset_id not in self._profile_cache:
            with self.store.lock:
                self._profile_cache[dataset_id] = build_profile(self.store, dataset_id)
        return self._profile_cache[dataset_id]


class Tool:
    def __init__(self, name: str, description: str, params_schema: type[BaseModel], fn: Callable):
        self.name, self.description, self.params_schema, self._fn = name, description, params_schema, fn

    def invoke(self, raw_params: dict, *, context: ToolContext) -> ToolResult:
        try:
            params = self.params_schema.model_validate(raw_params)
        except ValidationError as exc:
            return ToolResult(tool_name=self.name, success=False, summary=f"Invalid parameters: {exc}")
        try:
            result = self._fn(params, context)
            encoded = json.dumps(result.model_dump(), default=str, allow_nan=False)
            if len(encoded.encode("utf-8")) > context.settings.max_tool_output_bytes:
                return ToolResult(tool_name=self.name, success=False,
                                  summary="Tool output exceeds byte limit; aggregate or return fewer values.", truncated=True)
            # Ensure all downstream events and traces contain JSON-compatible values.
            return ToolResult.model_validate(json.loads(encoded))
        except ToolError as exc:
            return ToolResult(tool_name=self.name, success=False, summary=str(exc))
        except Exception as exc:  # noqa: BLE001 — intentional, see module docstring
            logger.exception("Unexpected error in tool %r", self.name)
            return ToolResult(tool_name=self.name, success=False, summary=f"Unexpected error: {exc}")


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool {tool.name!r} already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def descriptions(self) -> dict:
        return {
            name: {"description": t.description, "parameters_schema": t.params_schema.model_json_schema()}
            for name, t in self._tools.items()
        }

    def invoke(self, name: str, raw_params: dict, *, context: ToolContext) -> ToolResult:
        tool = self.get(name)
        if tool is None:
            return ToolResult(tool_name=name, success=False, summary=f"Unknown tool {name!r}. Available: {self.names()}")
        return tool.invoke(raw_params, context=context)


def build_default_registry() -> ToolRegistry:
    from app.analytics import BOUNDED_ANALYSIS_TOOL
    registry = ToolRegistry()
    for tool in (INSPECT_DATASET_TOOL, DESCRIBE_DATA_TOOL, RUN_SQL_TOOL, RUN_PYTHON_TOOL, RUN_ANALYSIS_TOOL, GENERATE_PLOT_TOOL):
        registry.register(tool)
    registry.register(BOUNDED_ANALYSIS_TOOL)
    return registry


# ============================================================================
# inspect_dataset — thin wrapper over app/data.py's build_profile
# ============================================================================


class InspectDatasetParams(BaseModel):
    dataset_id: str


def _inspect_dataset(params: InspectDatasetParams, context: ToolContext) -> ToolResult:
    try:
        profile = context.get_profile(params.dataset_id)
    except Exception as exc:
        raise ToolError(f"Could not profile dataset {params.dataset_id!r}: {exc}") from exc

    role_counts: dict[str, int] = {}
    for col in profile.columns:
        role_counts[col.role] = role_counts.get(col.role, 0) + 1
    summary = f"{profile.row_count} rows, {len(profile.columns)} columns ({', '.join(f'{n} {r}' for r, n in role_counts.items())})."
    return ToolResult(tool_name="inspect_dataset", success=True, summary=summary, data=profile.to_llm_json())


INSPECT_DATASET_TOOL = Tool(
    name="inspect_dataset",
    description=(
        "Return the full column profile of a loaded dataset: every column's role "
        "(numeric_measure / categorical_dimension / datetime / identifier), null "
        "percentage, and role-specific stats. Call this first if you haven't already."
    ),
    params_schema=InspectDatasetParams,
    fn=_inspect_dataset,
)

DESCRIBE_DATA_TOOL = Tool(
    name="describe_data", description=INSPECT_DATASET_TOOL.description,
    params_schema=InspectDatasetParams, fn=_inspect_dataset,
)


# ============================================================================
# run_sql — one read-only SELECT/WITH query, layered guardrails
# ============================================================================

FORBIDDEN_KEYWORDS = {
    "DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "CREATE", "TRUNCATE", "REPLACE", "MERGE", "GRANT", "REVOKE",
    "ATTACH", "DETACH", "COPY", "PRAGMA", "SET", "RESET", "CALL", "EXECUTE", "EXPORT", "IMPORT", "INSTALL", "LOAD",
    # filesystem-reading table functions — a plain "is this a SELECT" check
    # misses these entirely: SELECT * FROM read_csv_auto('/etc/passwd') is
    # a perfectly valid read-only SELECT unrelated to the uploaded dataset.
    "READ_CSV", "READ_CSV_AUTO", "READ_PARQUET", "READ_JSON", "READ_JSON_AUTO", "READ_TEXT", "READ_BLOB", "GLOB",
}
_FORBIDDEN_PATTERN = re.compile(r"\b(" + "|".join(FORBIDDEN_KEYWORDS) + r")\b", re.IGNORECASE)


def validate_readonly_sql(sql: str) -> None:
    """Raises ToolError unless `sql` is a single read-only SELECT/WITH
    statement free of FORBIDDEN_KEYWORDS. Not bulletproof (blocklists never
    are) but a reasonable layer for a project this size — see
    docs/architecture.md."""
    sql = sql.strip()
    if not sql:
        raise ToolError("Empty query.")

    statements = [s for s in sqlparse.parse(sql) if s.token_first(skip_cm=True) is not None]
    if len(statements) == 0:
        raise ToolError("Empty query.")
    if len(statements) > 1:
        raise ToolError("Only a single SQL statement is allowed — multi-statement input was rejected.")

    first_token = statements[0].token_first(skip_cm=True)
    first_word = (first_token.value if first_token else "").strip().upper()
    if first_word not in ("SELECT", "WITH"):
        raise ToolError(f"Only SELECT/WITH statements are allowed; this starts with {first_word or '(nothing)'!r}.")

    # A header or category named "DELETE" is data, not a keyword. The
    # isolated worker's SELECT parser and disabled external access remain
    # the execution boundary even for quoted function names.
    executable_tokens = " ".join(t.value for t in statements[0].flatten()
                                 if t.ttype not in sqlparse.tokens.Literal.String
                                 and t.ttype not in sqlparse.tokens.Comment)
    match = _FORBIDDEN_PATTERN.search(executable_tokens)
    if match:
        raise ToolError(f"Disallowed keyword in query: {match.group(1).upper()}")


def _json_safe_rows(rows: list[dict]) -> list[dict]:
    def convert(value):
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return float(value)
        return value

    return [{k: convert(v) for k, v in row.items()} for row in rows]


class RunSqlParams(BaseModel):
    dataset_id: str
    query: str


def _run_sql(params: RunSqlParams, context: ToolContext) -> ToolResult:
    context.get_profile(params.dataset_id)  # confirms dataset_id is known, warms the cache
    validate_readonly_sql(params.query)

    max_rows = context.settings.max_sql_result_rows
    cleaned_query = params.query.strip().rstrip(";")
    # The worker wraps this query with its own outer LIMIT.
    try:
        from app.sandbox import isolated_sql
        result = isolated_sql(context, params.dataset_id, cleaned_query, max_rows)
    except (ValueError, duckdb.Error) as exc:
        raise ToolError(f"Query failed: {exc}") from exc
    truncated = result.pop("truncated")
    result_rows = result["rows"]
    return ToolResult(
        tool_name="run_sql", success=True,
        summary=f"{len(result_rows)} row(s) returned" + (", truncated" if truncated else ""),
        data=result, truncated=truncated,
    )


RUN_SQL_TOOL = Tool(
    name="run_sql",
    description=(
        "Run a single read-only SELECT (or WITH ... SELECT) query against the dataset's "
        'table (named "dataset_<dataset_id>", in double quotes) and return up to a capped '
        "number of rows. No writes, no schema changes, no reading other files."
    ),
    params_schema=RunSqlParams,
    fn=_run_sql,
)


class RunPythonParams(BaseModel):
    dataset_id: str
    code: str


def _run_python(params: RunPythonParams, context: ToolContext) -> ToolResult:
    from app.sandbox import isolated_python
    try:
        data = isolated_python(context, params.dataset_id, params.code)
    except ValueError as exc:
        raise ToolError(f"{exc} Restricted Python forbids for/while statements, set(), object methods and mutation. "
                        "Use comprehensions with approved builtins, or use run_sql for grouped calculations and joins.") from exc
    return ToolResult(tool_name="run_python", success=True,
                      summary=f"Restricted Python completed on {data['sample_size']} rows.",
                      data=data, truncated=data["sampled"])


RUN_PYTHON_TOOL = Tool(
    name="run_python", params_schema=RunPythonParams, fn=_run_python,
    description=("Calculate with a restricted Python subset. data is a read-only mapping of column names to tuples "
                 "of up to 5000 values (nulls are None). Use comprehensions, arithmetic and builtins len/sum/min/max/round/sorted. "
                 "Only import math or statistics (no aliases); no other object attributes, files, network, loops, "
                 "functions, set(), object methods (including .count/.append), or mutation. "
                 "Prefer run_sql for distinct values, grouped aggregates, joins and decompositions. "
                 "Assign a JSON-compatible final value to result. "
                 "Example: import statistics\nresult = {'mean': statistics.mean([v for v in data['metric'] if v is not None])}"),
)


def _analytical_rows(context: ToolContext, dataset_id: str, sql: str, limit: int = 5000) -> list[tuple]:
    from app.sandbox import isolated_sql
    try:
        result = isolated_sql(context, dataset_id, sql, limit, internal=True)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return [tuple(row[c] for c in result["columns"]) for row in result["rows"]]


# ============================================================================
# run_analysis — 3 plain statistical operations, dispatched by tool_name
# ============================================================================

MAX_ROWS = 5000  # cap on rows pulled per analysis


def _validate_columns(context: ToolContext, dataset_id: str, *cols: str) -> None:
    known = {c.name for c in context.get_profile(dataset_id).columns}
    missing = [c for c in cols if c not in known]
    if missing:
        raise ToolError(f"Column(s) not found: {missing}. Available: {sorted(known)}")


class CompareGroupsParams(BaseModel):
    dataset_id: str
    metric_col: str
    group_col: str


class CalculateCorrelationParams(BaseModel):
    dataset_id: str
    col_x: str
    col_y: str


class DetectAnomaliesParams(BaseModel):
    dataset_id: str
    col: str
    threshold: float = 3.0  # standard deviations from the mean


_SCHEMAS: dict[str, type[BaseModel]] = {
    "compare_groups": CompareGroupsParams,
    "calculate_correlation": CalculateCorrelationParams,
    "detect_anomalies": DetectAnomaliesParams,
}


class RunAnalysisParams(BaseModel):
    tool_name: Literal["compare_groups", "calculate_correlation", "detect_anomalies"]
    parameters: dict

    @model_validator(mode="before")
    @classmethod
    def accept_flat_form(cls, data):
        # LLMs often send the parameters flat instead of nested. Wrap them,
        # inferring which analysis was meant from the parameter names.
        if isinstance(data, dict) and "parameters" not in data:
            params = {k: v for k, v in data.items() if k != "tool_name"}
            name = data.get("tool_name")
            if name is None:
                if "group_col" in params:
                    name = "compare_groups"
                elif "col_x" in params:
                    name = "calculate_correlation"
                elif "col" in params:
                    name = "detect_anomalies"
            return {"tool_name": name, "parameters": params}
        return data


def _compare_groups(p: CompareGroupsParams, context: ToolContext) -> ToolResult:
    _validate_columns(context, p.dataset_id, p.metric_col, p.group_col)
    table = quote_ident(context.store.table_for(p.dataset_id))
    m, g = quote_ident(p.metric_col), quote_ident(p.group_col)
    sql = (
        f"SELECT {g}::VARCHAR AS group_value, COUNT(*) AS n, AVG({m}) AS mean, MEDIAN({m}) AS median "
        f"FROM {table} WHERE {m} IS NOT NULL AND {g} IS NOT NULL GROUP BY {g} ORDER BY mean DESC LIMIT 20"
    )
    try:
        rows = _analytical_rows(context, p.dataset_id, sql)
    except duckdb.Error as exc:
        raise ToolError(f"Query failed: {exc}") from exc
    groups = [{"group": r[0], "n": r[1], "mean": float(r[2]), "median": float(r[3])} for r in rows]
    return ToolResult(
        tool_name="run_analysis", success=True,
        summary=f"{p.metric_col} broken down by {p.group_col} across {len(groups)} group(s), highest mean first.",
        data={"groups": groups, "group_column": p.group_col, "metric_column": p.metric_col,
              "note": "At most 20 groups by highest mean; excluded groups can change interpretation."},
        truncated=len(groups) == 20,
    )


def _calculate_correlation(p: CalculateCorrelationParams, context: ToolContext) -> ToolResult:
    _validate_columns(context, p.dataset_id, p.col_x, p.col_y)
    table = quote_ident(context.store.table_for(p.dataset_id))
    x, y = quote_ident(p.col_x), quote_ident(p.col_y)
    sql = f"SELECT {x}, {y} FROM {table} WHERE {x} IS NOT NULL AND {y} IS NOT NULL LIMIT {MAX_ROWS}"
    try:
        rows = _analytical_rows(context, p.dataset_id, sql)
    except duckdb.Error as exc:
        raise ToolError(f"Query failed: {exc}") from exc
    if len(rows) < 3:
        raise ToolError(f"Need at least 3 paired values, got {len(rows)}.")
    r, p_value = scipy_stats.pearsonr([row[0] for row in rows], [row[1] for row in rows])
    if not math.isfinite(r) or not math.isfinite(p_value):
        raise ToolError("Correlation is undefined for a constant or non-finite column.")
    return ToolResult(
        tool_name="run_analysis", success=True,
        summary=f"Pearson r = {r:.3f} (p = {p_value:.4f}, n = {len(rows)}) between {p.col_x} and {p.col_y}.",
        data={"n": len(rows), "pearson_r": float(r), "p_value": float(p_value),
              "columns": [p.col_x, p.col_y], "sampled": len(rows) == MAX_ROWS,
              "note": "Association only. Up to the first 5000 non-null pairs; sample may be biased."},
        truncated=len(rows) == MAX_ROWS,
    )


def _detect_anomalies(p: DetectAnomaliesParams, context: ToolContext) -> ToolResult:
    _validate_columns(context, p.dataset_id, p.col)
    table = quote_ident(context.store.table_for(p.dataset_id))
    q = quote_ident(p.col)
    sql = f"SELECT {q} FROM {table} WHERE {q} IS NOT NULL LIMIT {MAX_ROWS}"
    try:
        values = np.array([r[0] for r in _analytical_rows(context, p.dataset_id, sql)], dtype=float)
    except duckdb.Error as exc:
        raise ToolError(f"Query failed: {exc}") from exc
    if len(values) < 5:
        raise ToolError(f"Need at least 5 values, got {len(values)}.")

    mean, std = float(np.mean(values)), float(np.std(values))
    if std == 0:
        return ToolResult(tool_name="run_analysis", success=True, summary=f"No variance in {p.col}; no anomalies.", data={"anomaly_count": 0})
    anomaly_count = int(np.sum(np.abs((values - mean) / std) > p.threshold))
    return ToolResult(
        tool_name="run_analysis", success=True,
        summary=f"{anomaly_count} of {len(values)} values in {p.col} are more than {p.threshold} std devs from the mean.",
        data={"anomaly_count": anomaly_count, "total": len(values), "mean": mean, "std": std},
    )


def _run_analysis(params: RunAnalysisParams, context: ToolContext) -> ToolResult:
    schema = _SCHEMAS[params.tool_name]
    try:
        p = schema.model_validate(params.parameters)
    except Exception as exc:
        raise ToolError(f"Invalid parameters for {params.tool_name}: {exc}") from exc

    if isinstance(p, CompareGroupsParams):
        return _compare_groups(p, context)
    if isinstance(p, CalculateCorrelationParams):
        return _calculate_correlation(p, context)
    return _detect_anomalies(p, context)


RUN_ANALYSIS_TOOL = Tool(
    name="run_analysis",
    description=(
        'Call as {"tool_name": <name>, "parameters": {...}}. Parameter names are exact. '
        'compare_groups: {"dataset_id","metric_col","group_col"} (mean/median of a numeric column per category). '
        'calculate_correlation: {"dataset_id","col_x","col_y"} (Pearson r of two numeric columns). '
        'detect_anomalies: {"dataset_id","col"} (z-score outliers in one numeric column).'
    ),
    params_schema=RunAnalysisParams,
    fn=_run_analysis,
)


# ============================================================================
# generate_plot — matplotlib chart saved as PNG
# ============================================================================


class GeneratePlotParams(BaseModel):
    dataset_id: str
    x: str
    y: str
    group_by: str | None = None
    kind: Literal["line", "bar", "scatter"] = "bar"


def _draw(ax, kind: str, xs: list, ys: list, label: str | None = None) -> None:
    if kind == "line":
        ax.plot(xs, ys, marker="o", label=label)
    elif kind == "scatter":
        ax.scatter(xs, ys, label=label)
    else:
        ax.bar([str(v) for v in xs], ys, label=label)


def _generate_plot(p: GeneratePlotParams, context: ToolContext) -> ToolResult:
    known = {c.name for c in context.get_profile(p.dataset_id).columns}
    missing = [c for c in (p.x, p.y, p.group_by) if c and c not in known]
    if missing:
        raise ToolError(f"Column(s) not found: {missing}. Available: {sorted(known)}")

    table = quote_ident(context.store.table_for(p.dataset_id))
    x, y = quote_ident(p.x), quote_ident(p.y)
    if p.group_by:
        g = quote_ident(p.group_by)
        sql = f"SELECT {x}, {g}::VARCHAR, AVG({y}) FROM {table} WHERE {x} IS NOT NULL AND {y} IS NOT NULL GROUP BY {x}, {g} ORDER BY {x} LIMIT 500"
    else:
        sql = f"SELECT {x}, AVG({y}) FROM {table} WHERE {x} IS NOT NULL AND {y} IS NOT NULL GROUP BY {x} ORDER BY {x} LIMIT 500"

    try:
        rows = _analytical_rows(context, p.dataset_id, sql, 500)
    except duckdb.Error as exc:
        raise ToolError(f"Query failed: {exc}") from exc
    if not rows:
        raise ToolError("No data to plot for the given columns.")

    fig, ax = plt.subplots(figsize=(8, 5))
    if p.group_by:
        groups: dict[str, tuple[list, list]] = {}
        for xv, gv, yv in rows:
            groups.setdefault(gv, ([], []))
            groups[gv][0].append(xv)
            groups[gv][1].append(yv)
        for label, (xs, ys) in groups.items():
            _draw(ax, p.kind, xs, ys, label=label)
        ax.legend()
    else:
        _draw(ax, p.kind, [r[0] for r in rows], [r[1] for r in rows])

    ax.set_xlabel(p.x)
    ax.set_ylabel(p.y)
    ax.set_title(f"{p.y} by {p.x}" + (f", grouped by {p.group_by}" if p.group_by else ""))
    fig.autofmt_xdate()
    fig.tight_layout()

    context.settings.plot_dir.mkdir(parents=True, exist_ok=True)
    plot_id = f"plot_{uuid.uuid4().hex[:12]}"
    path = context.settings.plot_dir / f"{plot_id}.png"
    fig.savefig(path, dpi=100)
    plt.close(fig)

    return ToolResult(
        tool_name="generate_plot", success=True,
        summary=f"Saved a {p.kind} chart of {p.y} by {p.x}" + (f", grouped by {p.group_by}" if p.group_by else "") + ".",
        data={"plot_id": plot_id, "path": str(path), "url": f"/plots/{plot_id}.png",
              "note": "Chart averages y by x, up to 500 groups. This is not an independent statistical test."},
    )


GENERATE_PLOT_TOOL = Tool(
    name="generate_plot",
    description="Save a line/bar/scatter chart of y averaged by x, optionally grouped by a category, as a PNG. Returns a plot_id + path, not raw image bytes.",
    params_schema=GeneratePlotParams,
    fn=_generate_plot,
)
