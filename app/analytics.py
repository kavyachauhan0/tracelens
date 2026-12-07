"""Bounded, schema-independent analysis. Models select operations, never SQL or numbers."""
import re
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.data import NUMERIC_DUCKDB_TYPES, quote_ident
from app.tools import Tool, ToolContext, ToolError, ToolResult, _analytical_rows
from app.question_scope import requested_statistic

STATISTICS = Literal["mean", "median", "total", "count", "true_count", "maximum", "minimum", "missing_count", "missing_percent"]


class AnalysisChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["finish", "compare", "mix", "correlate", "associations"] = "finish"
    column: str | None = Field(default=None, max_length=256)
    columns: list[str] = Field(default_factory=list, max_length=5)
    reason: str = Field(default="The baseline already answers the descriptive question.", max_length=300)


class AnalysisParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str
    metric: str | None = None
    group: str | None = None
    action: Literal["overview", "mix", "correlate", "associations"] = "overview"
    column: str | None = None
    columns: list[str] = Field(default_factory=list, max_length=5)
    statistic: STATISTICS = "mean"


def is_numeric(col):
    return col["duckdb_type"].split("(")[0] in NUMERIC_DUCKDB_TYPES | {"BOOLEAN"}


def resolve_columns(profile, question, selections=None):
    """Transparent name matching; explicit UI choices override type-shape guesses."""
    selections = selections or {}
    cols = profile["columns"]
    by_name = {c["name"]: c for c in cols}
    numeric = [c for c in cols if is_numeric(c)]
    groups = [c for c in cols if c["role"] == "categorical_dimension" and c["unique_count"] <= 12]
    def tokens(text):
        stop={"is","are","a","an","the","of","for","per","in","by","to","has","have"}
        return {word[:-2] if len(word)>5 and word.endswith("ed") else word[:-1] if len(word) > 3 and word.endswith("s") else word
                for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in stop}
    words = tokens(question)
    def score(c):
        column_words = tokens(c["name"])
        return len(words & column_words) / max(1, len(column_words))
    def pick(items, preferred=None):
        if not items:
            return None
        ranked = sorted(items, key=lambda c: (score(c), c["role"] == preferred), reverse=True)
        return ranked[0]["name"]
    candidates = [c for c in numeric if (c["role"] != "identifier" or score(c)>0) and not re.search(r"(^id$|_id$|^id_)",c["name"],re.I)]
    metric = selections.get("metric") or pick(candidates, "numeric_measure")
    group_candidates=[c for c in groups if c["name"] != metric]
    def group_score(c):
        name=re.escape(c["name"].lower().replace("_"," "))
        suffix=re.escape(c["name"].lower().replace("_"," ").split()[-1])
        return (bool(re.search(r"\b(by|between|across|among)\s+(?:"+name+"|"+suffix+r")s?\b",question.lower())),score(c))
    group = selections.get("group") or (max(group_candidates,key=group_score)["name"] if group_candidates else None)
    control = selections.get("control")
    for key, name in (("metric", metric), ("group", group), ("control", control)):
        if name is not None and name not in by_name:
            raise ValueError(f"Unknown {key} column: {name}")
    if metric and not is_numeric(by_name[metric]):
        raise ValueError("Choose a numeric measure.")
    if (group is not None and group == metric) or (control is not None and control in {metric, group}):
        raise ValueError("Measure, group and control must be different columns.")
    if control and (not metric or not group):
        raise ValueError("Choose a measure and grouping column before selecting a composition control.")
    if control and (by_name[control]["unique_count"] > 20 or by_name[group]["unique_count"] > 20):
        raise ValueError("Composition comparisons support up to 20 distinct group and control values.")
    statistic = requested_statistic(question, metric, bool(metric and by_name[metric]["duckdb_type"] == "BOOLEAN"))
    ambiguous=bool(not selections.get("metric") and len(candidates)>1 and metric and score(by_name[metric])==0
                   and not re.search(r"\b(summari[sz]e|overview|describe|available measure)\b",question,re.I))
    requested=association_candidates(profile,metric,question) if metric and asks_for_factors(question) else []
    default=association_candidates(profile,metric) if metric else []
    return {"metric": metric, "group": group, "control": control, "statistic":statistic,"needs_metric_selection":ambiguous,"requested_factors":requested if requested!=default else []}


def local_followup(profile, question, scope):
    if scope.get("statistic","mean") != "mean":
        return AnalysisChoice(reason="The baseline directly computes the requested summary statistic.")
    others = [c for c in profile["columns"] if c["name"] not in {scope["metric"], scope["group"]}
              and c["role"] == "categorical_dimension" and 1 < c["unique_count"] <= 20]
    control = scope.get("control")
    if not control and any(w in question.lower() for w in ("mix", "account for", "adjust", "composition")):
        ranked=sorted(others,key=lambda c:sum(w in question.lower() for w in c["name"].lower().split("_")),reverse=True)
        control = next((c["name"] for c in ranked), None)
    if control and scope["metric"] and scope["group"]:
        return AnalysisChoice(action="mix", column=control, reason="Check whether the composition of this column tracks the group difference.")
    if asks_for_factors(question) and scope["metric"]:
        candidates = association_candidates(profile, scope["metric"], question)
        if candidates:
            return AnalysisChoice(action="associations", columns=candidates[:5], reason="Compare candidate factors against the outcome; group averages alone do not answer this question.")
    return AnalysisChoice()


def asks_for_factors(question):
    return bool(re.search(r"\b(why|associat\w*|correlat\w*|factor\w*|explain\w*|relat\w*|driver\w*|influenc\w*|affect\w*)\b", question.lower()))


def association_candidates(profile, metric, question=None):
    candidates = [c for c in profile["columns"] if c["name"] != metric and c["role"] not in {"identifier", "datetime"}
                  and c["unique_count"] > 1 and not re.search(r"(^id$|_id$|^id_)", c["name"], re.I)]
    numeric = [c["name"] for c in candidates if is_numeric(c)]
    categorical=[c["name"] for c in candidates if not is_numeric(c) and c["unique_count"]<=12]
    if question:
        words=set(re.findall(r"[a-z]+",question.lower()))
        matched=[]
        for c in candidates:
            tokens=set(re.findall(r"[a-z]+",c["name"].lower()))-{"is","per","the","of"}
            if tokens and len(tokens & words)/len(tokens)>=.5:
                matched.append(c["name"])
        if matched:
            return matched
    return numeric[:3]+categorical[:2]


def _analyse(p: AnalysisParams, context: ToolContext):
    profile = context.get_profile(p.dataset_id).to_llm_json()
    # This controlled operation never joins secondary uploads. Avoid copying
    # unrelated tables into each isolated worker snapshot.
    context = replace(context,allowed_dataset_ids=[p.dataset_id])
    names = {c["name"]: c for c in profile["columns"]}
    for name in (p.metric, p.group, p.column, *p.columns):
        if name is not None and name not in names:
            raise ToolError(f"Unknown column: {name}")
    table = quote_ident(context.store.table_for(p.dataset_id))
    if p.metric is None:
        if p.action != "overview":
            raise ToolError("This follow-up needs a numeric measure.")
        return ToolResult(tool_name="bounded_analysis", success=True, summary="Dataset quality overview.", data={
            "operation": "quality", "row_count": profile["row_count"],
            "rows": [{"column": c["name"], "type": c["duckdb_type"], "missing_percent": c["null_percentage"],
                      "distinct": c["unique_count"]} for c in profile["columns"][:40]],
            "columns_omitted": max(0, len(profile["columns"]) - 40)})
    if not is_numeric(names[p.metric]):
        raise ToolError("Measure must be numeric.")
    metric = quote_ident(p.metric)
    binary = names[p.metric]["duckdb_type"] == "BOOLEAN"
    scale = 100 if binary else 1
    val = f"CASE WHEN isfinite(TRY_CAST({metric} AS DOUBLE)) THEN TRY_CAST({metric} AS DOUBLE)*{scale} END"
    group = quote_ident(p.group) if p.group else None
    if p.action == "associations":
        selected = p.columns or association_candidates(profile, p.metric)[:5]
        if not selected:
            raise ToolError("No candidate factor columns are available for this measure.")
        queries = []
        for name in dict.fromkeys(selected):
            col = names[name]
            if name == p.metric or col["role"] in {"identifier", "datetime"} or re.search(r"(^id$|_id$|^id_)", name, re.I):
                raise ToolError("Choose explanatory measurements or categories, not the outcome, identifier or date.")
            x = quote_ident(name)
            literal = "'" + name.replace("'", "''") + "'"
            if is_numeric(col):
                queries.append(f"""SELECT {literal} AS factor, 'numeric' AS factor_type, count(*) AS pairs,
                    CASE WHEN stddev_pop(v)>0 AND stddev_pop(x)>0 THEN corr(v,x) END AS correlation,
                    avg(v) FILTER(WHERE x<=q1) AS lower_mean, avg(v) FILTER(WHERE x>=q3) AS upper_mean,
                    count(*) FILTER(WHERE x<=q1) AS lower_n, count(*) FILTER(WHERE x>=q3) AS upper_n,
                    max(q1) AS lower_cutoff, max(q3) AS upper_cutoff,
                    avg(v) FILTER(WHERE x>=q3)-avg(v) FILTER(WHERE x<=q1) AS gap,
                    NULL::VARCHAR AS lower_group, NULL::VARCHAR AS upper_group, false AS possible_outcome_label
                    FROM (SELECT *, quantile_cont(x,0.25) OVER() AS q1, quantile_cont(x,0.75) OVER() AS q3
                      FROM (SELECT {val} AS v, TRY_CAST({x} AS DOUBLE) AS x FROM {table})
                      WHERE v IS NOT NULL AND isfinite(x))""")
            else:
                if col["unique_count"] > 12:
                    raise ToolError("Factor screening supports at most 12 levels per categorical column.")
                queries.append(f"""SELECT {literal}, 'categorical', sum(n), NULL::DOUBLE,
                    min(m), max(m), arg_min(n,m), arg_max(n,m), NULL::DOUBLE, NULL::DOUBLE,
                    max(m)-min(m), arg_min(g,m), arg_max(g,m),
                    count(*)>=3 AND count(*) FILTER(WHERE previous_max IS NOT NULL AND lo<previous_max)=0
                    FROM (SELECT *,max(hi) OVER(ORDER BY lo ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS previous_max
                    FROM (SELECT CAST(g AS VARCHAR) AS g, count(*) AS n, avg(v) AS m, min(v) AS lo, max(v) AS hi
                      FROM (SELECT {val} AS v, {x} AS g FROM {table})
                      WHERE v IS NOT NULL AND g IS NOT NULL GROUP BY g HAVING count(*)>=5))""")
        raw = _analytical_rows(context, p.dataset_id, " UNION ALL ".join(f"({q})" for q in queries), limit=5)
        keys = ["factor", "factor_type", "pairs", "correlation", "lower_mean", "upper_mean", "lower_n", "upper_n", "lower_cutoff", "upper_cutoff", "gap", "lower_group", "upper_group", "possible_outcome_label"]
        rows = [dict(zip(keys, row)) for row in raw]
        return ToolResult(tool_name="bounded_analysis", success=True, summary="Screened candidate factors using correlations and outcome comparisons.", data={
            "operation":"associations", "metric":p.metric, "rows":rows,
            "binary_outcome":binary,"unit":"percent" if binary else "unspecified",
            "tested_columns":selected,
            "warnings":[f"{r['factor']} partitions the observed outcome into ordered bands (allowing tied boundaries) and may encode its definition. This heuristic flags possible outcome leakage, not proof of derivation; it is withheld from external-driver rankings." for r in rows if r["possible_outcome_label"]],
            "method":"Unadjusted pairwise associations; numeric comparisons use bottom/top factor quartile cutoffs, including ties. Categorical groups need at least five rows. Perfectly separated outcome-like categories are flagged, not assumed external drivers. Counts are records, not independent entities."})
    if p.action == "overview":
        # UNION keeps the full-data denominator beside bounded group results.
        stats = "count(*) AS rows, count(v) AS valid, avg(v) AS mean, median(v) AS median, sum(v) AS total, min(v) AS minimum, max(v) AS maximum, count(*) FILTER(WHERE missing) AS missing_count, 100.0*count(*) FILTER(WHERE missing)/count(*) AS missing_percent, count(*)-count(v)-count(*) FILTER(WHERE missing) AS nonfinite_count"
        grouped = "UNION ALL SELECT false, CAST(g AS VARCHAR), " + stats + " FROM base GROUP BY g" if group else ""
        sql = f"WITH base AS (SELECT {val} AS v, {group or 'NULL'} AS g, {metric} IS NULL AS missing FROM {table}) SELECT true AS overall, NULL::VARCHAR AS segment, {stats} FROM base {grouped} ORDER BY overall DESC, rows DESC, segment NULLS LAST LIMIT 14"
        raw = _analytical_rows(context, p.dataset_id, sql, limit=14)
        rows = [dict(zip(["overall", "segment", "rows", "valid", "mean", "median", "total", "minimum", "maximum", "missing_count", "missing_percent", "nonfinite_count"], r)) for r in raw]
        for row in rows:
            row["count"] = row["rows"]
            row["share_of_total_percent"] = 100*row["total"]/rows[0]["total"] if row["total"] is not None and rows[0]["total"] and rows[0]["total"]>0 and all((r["total"] or 0)>=0 for r in rows) else None
            if binary:
                row["true_count"] = round(row["total"]/100) if row["total"] is not None else 0
        truncated = len(rows) > 13
        return ToolResult(tool_name="bounded_analysis", success=True, summary="Full-data summary and up to 12 groups.",
                          truncated=truncated, data={"operation": "overview", "metric": p.metric, "group": p.group,
                          "rows": rows[:13], "group_limit": 12, "groups_truncated": truncated,
                          "statistic":p.statistic,"binary_outcome":binary,"unit":"percent" if binary else "unspecified"})
    if p.action == "correlate":
        if not p.column or p.column == p.metric or not is_numeric(names[p.column]):
            raise ToolError("Correlation needs a different numeric column.")
        x = quote_ident(p.column)
        sql = f"SELECT count(*), CASE WHEN stddev_pop(v) > 0 AND stddev_pop(x) > 0 THEN corr(v, x) END FROM (SELECT {val} AS v, TRY_CAST({x} AS DOUBLE) AS x FROM {table}) WHERE v IS NOT NULL AND isfinite(x)"
        n, corr = _analytical_rows(context, p.dataset_id, sql)[0]
        return ToolResult(tool_name="bounded_analysis", success=True, summary="Pearson correlation over finite pairs.",
                          data={"operation": "correlate", "metric": p.metric, "column": p.column,
                                "rows": [{"pairs": n, "pearson_r": corr}]})
    if not group or not p.column or p.column in {p.metric, p.group}:
        raise ToolError("Mix analysis needs three different measure, group and control columns.")
    if names[p.group]["unique_count"] > 20 or names[p.column]["unique_count"] > 20:
        raise ToolError("Mix analysis supports at most 20 distinct groups and control levels.")
    control = quote_ident(p.column)
    sql = f"""WITH base AS (SELECT {val} AS v, {group} AS g, {control} AS c FROM {table}),
        clean AS (SELECT * FROM base WHERE g IS NOT NULL AND c IS NOT NULL AND v IS NOT NULL),
        pooled AS (SELECT c, avg(v) AS pooled_mean, count(DISTINCT g) AS owners FROM clean GROUP BY c),
        cells AS (SELECT g, c, count(*) AS n, avg(v) AS m FROM clean GROUP BY g,c)
        SELECT CAST(g AS VARCHAR), sum(n), sum(n*m)/sum(n), sum(n*pooled_mean)/sum(n), count(*),
               100.0*sum(CASE WHEN owners>1 THEN n ELSE 0 END)/sum(n), list(CAST(c AS VARCHAR))
        FROM cells JOIN pooled USING(c) GROUP BY g ORDER BY 3 DESC, 1"""
    raw = _analytical_rows(context, p.dataset_id, sql, limit=20)
    rows = [dict(zip(["segment", "valid", "actual_mean", "mix_expected_mean", "control_levels", "shared_control_rows_percent", "_levels"], r)) for r in raw]
    contrast = None
    warnings = []
    if len(rows) >= 2:
        a, b = rows[0], rows[-1]
        observed = a["actual_mean"] - b["actual_mean"]
        expected = a["mix_expected_mean"] - b["mix_expected_mean"]
        contrast = {"higher_group": a["segment"], "lower_group": b["segment"], "observed_gap": observed,
                    "mix_gap": expected, "remaining_gap": observed - expected,
                    "shared_control_levels":len(set(a["_levels"]) & set(b["_levels"]))}
        if contrast["shared_control_levels"] == 0:
            warnings.append("The compared groups share no control levels. This dataset cannot separate their group differences from control-level differences; a matching pooled benchmark is not evidence that the control explains the gap.")
        if a["shared_control_rows_percent"] == 0 and b["shared_control_rows_percent"] == 0:
            warnings.append("Both compared groups are sole contributors to their control-level means. The pooled benchmark reproduces this contrast by construction; its zero residual is circular, not evidence that no other influences exist.")
    for row in rows:
        row.pop("_levels")
    return ToolResult(tool_name="bounded_analysis", success=True, summary="Descriptive pooled-rate composition comparison.",
                      data={"operation": "mix", "metric": p.metric, "group": p.group, "control": p.column,
                            "rows": rows, "included_rows": sum(r["valid"] for r in rows),
                            "excluded_rows": profile["row_count"] - sum(r["valid"] for r in rows), "contrast": contrast,
                            "warnings":warnings,"binary_outcome":binary,"unit":"percentage points" if binary else "unspecified",
                            "method": "Apply pooled control-level means to each group's observed control weights. In-sample descriptive benchmark, not an adjusted effect or a causal explanation."})


BOUNDED_ANALYSIS_TOOL = Tool("bounded_analysis", "Validated summary, composition or correlation analysis.", AnalysisParams, _analyse)


def computed_claims(observations):
    """Every numeric sentence is formatted directly from the cited tool result."""
    from app.llm_schemas import EvidenceItem
    claims = []
    def add(text, obs, kind="observation", factor=None, category=""):
        claims.append(EvidenceItem(id=f"c{len(claims)+1}", claim=text, evidence_ids=[obs.step_id], kind=kind, factor=factor,category=category))
    def fmt(x):
        if round(x,3)==0:
            return "0"
        return f"{x:,.3f}".rstrip("0").rstrip(".")
    for o in observations:
        if not o.success or not o.data:
            continue
        d = o.data
        measure=d.get("metric","") + (" (true-outcome percentage)" if d.get("binary_outcome") else "")
        if d["operation"] == "quality":
            add(f"The dataset contains {d['row_count']:,} rows. No numeric measure was selected; this report covers data quality only.", o)
        elif d["operation"] == "overview":
            overall = d["rows"][0]
            stat=d.get("statistic","mean")
            label={"mean":"Mean","median":"Median","total":"Total","count":"Record count","true_count":"True-outcome count","maximum":"Maximum","minimum":"Minimum","missing_count":"Missing-value count","missing_percent":"Missing-value percentage"}[stat]
            if overall["valid"] or stat in {"count","true_count","missing_count","missing_percent"}:
                suffix="%" if stat=="missing_percent" or (d.get("binary_outcome") and stat in {"mean","median","maximum","minimum"}) else ""
                label="Percentage of true outcomes" if d.get("binary_outcome") and stat=="mean" else label
                add(f"{label} for {d['metric']}: {fmt(overall[stat])}{suffix}. There are {overall['valid']:,} finite values, {overall.get('missing_count',0):,} missing values and {overall.get('nonfinite_count',0):,} non-finite values out of {overall['rows']:,} records.", o,category="overall")
                groups = [r for r in d["rows"][1:] if r.get(stat) is not None]
                if groups:
                    hi, lo = max(groups, key=lambda r:r[stat]), min(groups, key=lambda r:r[stat])
                    scope = "Among the displayed groups" if o.truncated else "Across groups"
                    label = lambda r: "(missing)" if r["segment"] is None else repr(r["segment"])
                    add(f"{scope}, {stat.replace('_',' ')} for {d['metric']} ranges from {fmt(lo[stat])}{suffix} in {label(lo)} (records={lo['rows']}, finite n={lo['valid']}) to {fmt(hi[stat])}{suffix} in {label(hi)} (records={hi['rows']}, finite n={hi['valid']}).", o, "observation", d["group"],"groups")
                    values="; ".join(f"{label(r)}: {fmt(r[stat])}{suffix}" for r in sorted(groups,key=lambda r:r[stat],reverse=True))
                    shares=f" The highest group's share of the overall total is {fmt(hi['share_of_total_percent'])}%." if stat=="total" and hi.get("share_of_total_percent") is not None else ""
                    add(f"{stat.replace('_',' ').capitalize()} by {d['group']}: {values}.{shares}",o,factor=d["group"],category="breakdown")
            else:
                add(f"{d['metric']} has no finite numeric values across {overall['rows']:,} rows; no mean can be computed.", o)
        elif d["operation"] == "mix" and d["contrast"]:
            c = d["contrast"]
            units=" percentage points" if d.get("binary_outcome") else ""
            add(f"Using pooled {d['control']} means, the benchmark gap between {c['higher_group']!r} and {c['lower_group']!r} is {fmt(c['mix_gap'])}{units}; their observed mean gap is {fmt(c['observed_gap'])}{units}, leaving an arithmetic residual of {fmt(c['remaining_gap'])}{units}. These groups share {c.get('shared_control_levels',0)} control levels. This benchmark does not establish what explains the gap or rule out other influences.", o, "association", d["control"])
            if d.get("warnings"):
                add(" ".join(d["warnings"]),o,"observation",d["control"])
        elif d["operation"] == "correlate":
            row = d["rows"][0]
            if row["pearson_r"] is not None:
                add(f"Pearson correlation between {d['metric']} and {d['column']}: {fmt(row['pearson_r'])} across {row['pairs']:,} finite pairs. Correlation does not establish causation.", o, "association", d["column"])
        elif d["operation"] == "associations":
            rows = sorted([r for r in d["rows"] if not r.get("possible_outcome_label")], key=lambda r:abs(r["correlation"] or 0), reverse=True)
            for row in rows[:5]:
                if not row["pairs"] or row["pairs"] < 8 or row["lower_mean"] is None or row["upper_mean"] is None:
                    continue
                if row["factor_type"] == "numeric":
                    if row["correlation"] is None or row["lower_cutoff"] == row["upper_cutoff"]:
                        continue
                    units=" percentage points" if d.get("binary_outcome") else ""
                    add(f"For {row['factor']}, Pearson correlation with {measure} is {fmt(row['correlation'])} across {row['pairs']} records. "
                        f"The highest quarter (at least {fmt(row['upper_cutoff'])}, n={row['upper_n']}) averages {fmt(row['upper_mean'])} {measure}, "
                        f"versus {fmt(row['lower_mean'])} in the lowest quarter (at most {fmt(row['lower_cutoff'])}, n={row['lower_n']}); "
                        f"the upper-minus-lower difference is {fmt(row['gap'])}{units}. Quartile-cutoff groups include ties. This is an unadjusted association, not causation.", o, "association", row["factor"])
                else:
                    suffix="%" if d.get("binary_outcome") else ""
                    units=" percentage points" if d.get("binary_outcome") else ""
                    add(f"By {row['factor']}, average {d['metric']} is {fmt(row['upper_mean'])}{suffix} for {row['upper_group']!r} (n={row['upper_n']}) "
                        f"and {fmt(row['lower_mean'])}{suffix} for {row['lower_group']!r} (n={row['lower_n']}), a difference of {fmt(row['gap'])}{units}. "
                        "These unadjusted groups each have at least five records; this does not establish causation.", o, "association", row["factor"])
    return claims
