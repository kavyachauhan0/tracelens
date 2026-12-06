# PROJECT BRIEF: Autonomous Data-Investigation Agent

You are building a production-quality, agentic root-cause-analysis system — NOT a chatbot that
generates one-off pandas code. Follow this spec closely. Build incrementally in the order given
at the end, committing working code at each milestone.

## 1. What we're building

A user uploads **any tabular dataset** (CSV, and ideally Parquet too) — the system must not
assume a fixed schema like "sales/customers/marketing." It should work equally well on a student
grades CSV, a support-ticket log, or an e-commerce orders table. The user asks a business/research
question about it (e.g. "Why did revenue fall in Q3?", "Why is churn rising?", "What's driving
the drop in average rating?"). The system:

1. Profiles the data automatically (schema, quality, stats, relationships) WITHOUT sending raw
   rows to the LLM, and WITHOUT hardcoding any column names.
2. Maps the user's question onto the actual columns present in this specific dataset (which
   numeric column is the "metric," which datetime column is the time axis, which categorical
   columns are candidate breakdown dimensions) as an explicit structured step before any
   hypothesis generation.
3. Uses an LLM as a **planner/reasoner** that generates hypotheses, picks the next analytical
   action, and updates its beliefs after each observation.
4. Executes every analytical action through a small, fixed set of **validated tools** (SQL,
   Python stats functions, filtering, plotting) — the LLM never executes arbitrary code directly.
5. Loops (plan → tool call → observe → update state) until an evidence-sufficiency condition is
   met or iteration/time budgets are hit.
6. Produces a final report where every claim is explicitly tied to supporting evidence, and
   correlation vs. causation is never conflated.

The core architectural rule: **the LLM decides what to do next; Python/SQL do the actual work.**
Never let the model free-write and execute Python.

## 2. Tech stack — FREE TIER ONLY, with limits handled

- **Language/runtime**: Python 3.12
- **API layer**: FastAPI (async), served with `uvicorn`
- **Analytical engine**: DuckDB (query CSV/Parquet directly, zero-cost, in-process — no external
  DB needed for analysis) + Pandas/NumPy/SciPy for statistical functions
- **Database (state/history)**: SQLite for local dev (zero-cost, file-based); make the connection
  string swappable via env var so it can later point to a free-tier Postgres (e.g. Supabase or
  Neon free tier) without code changes
- **LLM provider**: Abstract the LLM behind a single `llm/client.py` interface with a provider
  adapter pattern. Implement at least TWO backends so the app is never blocked by one provider's
  free-tier limits:
  1. **Google Gemini API** (free tier with RPM/TPM/RPD quotas) — use it for structured JSON
     output (function-calling / JSON schema mode). Check the current free-tier model list in
     AI Studio rather than hardcoding a model name that may be deprecated.
  2. **Groq API** (free tier, fast open-weight models) as a fallback
  Optionally support a **local Ollama** model (fully free, no network, CPU-compatible with small
  models like `llama3.1:8b` or `qwen2.5:7b`) as a third backend for offline/dev use and for the
  evaluation harness so benchmark runs don't burn API quota.
  Make the active backend selectable via an env var (`LLM_PROVIDER=gemini|groq|ollama`).
- **Frontend**: Next.js (free Vercel hobby tier) calling the FastAPI backend. Do NOT put the
  agent loop itself inside a Vercel serverless function — those have execution time limits, and
  a multi-step agent investigation can run long. Deploy FastAPI separately on a free tier that
  allows longer-running processes (e.g. Render free web service, Railway free tier, or Fly.io
  free allowance) and have the Next.js app call it over HTTPS. Document this in the README.
- **Everything else**: no paid SaaS. No vector DB service — if you add semantic memory, use
  `sentence-transformers` (local, CPU-only, free) + a local FAISS index (free, in-process), not a
  hosted vector DB. No GPU dependency anywhere in the stack — everything must run on CPU.

### Free-tier limit handling (implement all of these — do not skip)
- **Rate limiting**: wrap every LLM call in a token-bucket / sliding-window limiter matching the
  active provider's published RPM/TPM. Make the limits config values (not hardcoded), since free
  tiers change.
- **Retry with backoff**: exponential backoff + jitter on 429/5xx responses, max 3–5 retries,
  then fail the iteration gracefully (log it, mark the step as failed, let the agent decide to
  replan or stop) rather than crashing the investigation.
- **Provider fallback**: if the primary LLM provider is rate-limited or erroring, automatically
  fall back to the secondary provider for that call (log the switch).
- **Token budget control**: never send raw dataframes to the LLM. Only send the compact profile
  JSON (schema + summary stats), not full rows. Truncate/summarize tool outputs before feeding
  them back into the next planning call if they're large (e.g. cap SQL result rows shown to the
  LLM at ~50, with a note that more rows exist).
- **Caching**: cache dataset profiling results and repeated identical tool calls (same tool +
  same params) within an investigation so the agent doesn't re-spend LLM/tool budget re-deriving
  something it already knows.
- **Local test mode**: the evaluation harness (Section 10) must be runnable against the Ollama
  backend or a mocked LLM so CI/benchmarking never depends on a paid or rate-limited external
  call.

## 3. Dataset handling — must generalize to ANY uploaded file, not a fixed schema

Do not hardcode column names like `revenue`, `region`, `product` anywhere in the codebase. On
upload:
1. Load the file into DuckDB (`read_csv_auto` / `read_parquet`), let DuckDB infer types.
2. Auto-classify every column as one of: **numeric measure**, **categorical dimension**,
   **datetime**, or **identifier/high-cardinality text** (e.g. >50% unique values → treat as an
   ID, not a groupable dimension, and exclude it from group-by suggestions and join-key
   candidates unless it matches another table's column).
3. Build a `DatasetProfile`: row count, per-column type + null % + (for numeric) min/max/mean/
   median/std/percentiles, (for categorical) top-N values + frequencies, (for datetime) min/max
   date and inferred granularity (daily/monthly/etc.), plus candidate join keys across datasets
   if the user uploaded more than one file (matching column names/types with high overlap).
4. Pass ONLY this compact profile JSON to the LLM — never raw rows — so behavior is identical
   whether the file has 3 columns or 300, whatever they're named, across any domain.
5. **Question-to-schema mapping step**: before hypothesis generation, have the LLM produce a
   structured mapping of the user's question onto the actual available columns — e.g.
   `{"target_metric_column": "order_total", "time_column": "order_date",
   "candidate_dimensions": ["region", "channel", "customer_segment"]}`. This is the step that
   makes the whole system schema-agnostic instead of a sales-specific tool. If no plausible
   numeric column matches the question, surface a clarifying prompt to the user (e.g. a dropdown
   of numeric columns) rather than guessing.

Handle the unhappy paths explicitly: no datetime column found (skip time-based hypotheses and
tell the user why), no numeric column matching the question, very large files (sample for
profiling stats but run actual aggregations via DuckDB on the full data, which stays performant
on CPU at hundreds of thousands to low millions of rows), multiple uploaded files where DuckDB
should detect and expose join-key candidates rather than requiring the user to specify them.

## 4. What "finished" question understanding looks like

```json
{
  "objective": "Identify causes of decline in <mapped target metric>",
  "target_metric_column": "revenue",
  "time_column": "order_date",
  "comparison_period": {"a": "Q2", "b": "Q3"},
  "candidate_dimension_columns": ["region", "product", "customer_segment"],
  "investigation_type": "root_cause_analysis"
}
```

Generate this via structured output (JSON schema / function-calling mode), and validate it against
a Pydantic model before doing anything else — schema-valid output can still be semantically wrong
(e.g. pointing at a column that doesn't exist), so re-check field values against the actual
`DatasetProfile` column list.

## 5. Tool layer (implement these six tools)

1. **`inspect_dataset(dataset_id)`** → returns the generalized `DatasetProfile` from Section 3.
2. **`run_sql(dataset_ids, query)`** → executes via DuckDB against whatever tables/columns exist
   for this upload. **Enforce read-only**: parse with `sqlparse`, allow only a single
   `SELECT`/`WITH` statement, reject `DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|ATTACH|COPY|PRAGMA`
   and multi-statement input. Cap returned rows (e.g. 200) with a `truncated: bool` flag. Also
   validate that every referenced column actually exists in the current dataset's profile before
   executing.
3. **`run_python_analysis(tool_name, parameters)`** → dispatches to an allow-listed set of
   functions operating on whatever columns are passed in as parameters (never hardcoded):
   `compare_groups(metric_col, group_col, filters)`, `calculate_correlation(col_x, col_y)`,
   `detect_anomalies(col, method)`. No `eval`/`exec` of model-provided code, ever.
4. **`filter_data(dataset_id, filters)`** → returns a reference/handle to a filtered view (don't
   serialize full filtered data back to the LLM).
5. **`generate_plot(dataset_id, x, y, group_by=None, kind="line")`** → saves a PNG/SVG, returns
   an id + short description for the UI, not raw image bytes to the LLM.
6. **`calculate_statistics(tool_name, parameters)`** → mean/median/pct-change, variance, outlier
   detection (z-score/IQR), correlation, and a simple t-test if time allows. All CPU-only via
   scipy/numpy — no model training involved anywhere in this project.

Every tool call is validated with a Pydantic input schema, and every column name referenced is
checked against the live `DatasetProfile` before execution — this double-check is what actually
enforces schema-agnosticism rather than just hoping the LLM gets it right.

## 6. Agent state (pydantic)

```python
class Hypothesis(BaseModel):
    id: str
    description: str
    status: Literal["untested", "supported", "rejected", "uncertain"]
    confidence: float
    required_evidence: list[str]

class Observation(BaseModel):
    tool: str
    parameters: dict
    result_summary: str
    hypothesis_ids: list[str]
    timestamp: datetime

class InvestigationState(BaseModel):
    investigation_id: str
    question: str
    objective: dict            # structured question-to-schema mapping, Section 4
    dataset_profiles: list[dict]
    hypotheses: list[Hypothesis]
    observations: list[Observation]
    completed_actions: list[dict]
    iteration: int
    status: Literal["running", "finished", "failed", "budget_exceeded"]
```

## 7. Agent loop

```
while state.status == "running":
    context = build_agent_context(state)      # question + objective + profiles + hypotheses + last N observations
    decision = planner.decide(context)         # structured LLM call -> {tool_call | final_report}

    validate_against_schema(decision)
    validate_columns_exist(decision, state)    # every referenced column must be in the live profile
    if is_duplicate_action(decision, state):   # same tool+params already run with no new reason
        force_replan_or_stop(state)
        continue

    check_budget(state)                        # iteration cap, tool-call cap, wall-clock timeout

    if decision.type == "tool_call":
        result = execute_tool(decision)         # through registry, with pydantic validation
        state.observations.append(result)
        state = hypothesis_updater(state, result)
        emit_event(state, "TOOL_RESULT")
    elif decision.type == "final":
        if not stopping.evidence_is_sufficient(state):
            continue
        report = report_generator.build(state)
        state.status = "finished"
        emit_event(state, "FINISHED")

    state.iteration += 1
```

Hard limits (config values, not magic numbers in code):
- `MAX_ITERATIONS` (e.g. 12)
- `MAX_TOOL_CALLS` (e.g. 15)
- `INVESTIGATION_TIMEOUT_SECONDS`
- duplicate-action detection (same tool + same params + no new justification → block and force
  the planner to either justify or pick a different action)

Stopping condition (`stopping.py`) requires ALL of:
- at least one validated tool result exists
- no unresolved contradiction between the top hypothesis and any observation
- the LLM's own `expected_information_gain` for the best remaining candidate action is below a
  threshold, OR the iteration/tool-call budget is reached

## 8. Report generation — correlation vs. causation guardrail

Build the final report from a structured evidence package, not a raw transcript summary:

```json
{
  "question": "...",
  "confirmed_findings": [...],
  "supporting_evidence": [{"claim": "...", "tool": "...", "result": "...", "hypothesis_id": "..."}],
  "rejected_hypotheses": [...],
  "uncertain_hypotheses": [...],
  "limitations": ["This analysis is correlational; it does not establish causality between X and Y."]
}
```

The report generator prompt must explicitly separate **Observed** (raw numbers), **Association**
(two things moved together), and **Causality** (never claimed unless the analysis specifically
supports it) — encode this as three separate schema fields, not prose the model might blur
together.

## 9. Reliability / guardrail layer

```
LLM output -> Pydantic schema validation -> column-existence validation -> policy validation
(SQL allow-list, tool allow-list, parameter bounds) -> execution -> result validation ->
state update
```

- SQL: parse with `sqlparse`, reject anything that isn't a single `SELECT`/`WITH` statement,
  reject multiple statements, reject references to tables/columns not in the current dataset
  registry.
- Tool params: validate against each tool's Pydantic schema; reject nonexistent column names
  with a clear error the planner can see and react to next iteration.
- Never let a single tool failure crash the loop — catch, log as a failed observation, let the
  agent replan.
- Structured LLM outputs: add a semantic validation pass (does the SQL/tool call actually
  reference columns that exist in this dataset's profile?) before execution, every time.

## 10. Evaluation harness

Build `app/evaluation/`:
- `datasets.py`: generate ~10–15 synthetic datasets **spanning different domains and schemas**
  (not just sales) — e.g. e-commerce orders, support tickets, student performance, subscription
  churn — each with a known, injected root cause, paired with a natural-language question and a
  ground-truth answer. Varying the schema across benchmark datasets is itself part of proving the
  system is schema-agnostic, not just fast to eyeball on one demo file.
- `metrics.py`, computed per run: root-cause accuracy, valid tool-call rate, SQL validity rate,
  evidence-grounding rate (every claim traces to an observation), average tool calls per
  investigation, hallucination rate (unsupported claims), failure-recovery rate (inject bad SQL,
  missing column, empty result, tool timeout, malformed LLM JSON; measure recovery vs. crash).
- `runner.py`: CLI entrypoint (`python -m app.evaluation.runner`) that runs the full benchmark
  against whichever `LLM_PROVIDER` is configured (prefer `ollama` or a mocked provider for CI/
  repeated runs so this never burns paid/free-tier quota) and writes a results table to
  `docs/evaluation.md`.

## 11. Frontend requirements (Next.js)

- Dataset upload (drag-and-drop CSV/Parquet, any schema)
- Question input box
- A results panel showing the question-to-schema mapping (Section 4) before the investigation
  starts, so the user can confirm/correct it if the LLM mapped the wrong column
- Live investigation timeline via Server-Sent Events (`/investigations/{id}/events`): `STARTED`,
  `PROFILED_DATA`, `MAPPED_QUESTION`, `GENERATING_HYPOTHESES`, `TOOL_CALL`, `TOOL_RESULT`,
  `HYPOTHESIS_UPDATE`, `REASONING`, `FINISHED`
- Hypothesis cards with live confidence values
- Final report view: findings, evidence list (each linked to its source tool call), limitations
- Charts rendered from `generate_plot` outputs

## 12. What NOT to build in v1

No multi-agent orchestration, no arbitrary LLM-generated-and-executed Python, no hosted vector
DB, no enterprise auth, no multi-gigabyte dataset support, no more than the six tools above, no
GPU/ML-model-training anywhere.

## 13. Repository structure

```
autonomous-data-investigator/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── upload.py
│   │   ├── investigate.py
│   │   └── history.py
│   ├── agent/
│   │   ├── loop.py
│   │   ├── planner.py
│   │   ├── state.py
│   │   ├── hypotheses.py
│   │   ├── stopping.py
│   │   └── prompts.py
│   ├── tools/
│   │   ├── registry.py
│   │   ├── profiling.py
│   │   ├── sql.py
│   │   ├── python_analysis.py
│   │   ├── filtering.py
│   │   ├── statistics.py
│   │   └── visualization.py
│   ├── data/
│   │   ├── ingestion.py
│   │   ├── schemas.py
│   │   └── profiling.py
│   ├── memory/
│   │   ├── short_term.py
│   │   ├── long_term.py
│   │   └── embeddings.py
│   ├── llm/
│   │   ├── client.py
│   │   ├── providers/
│   │   │   ├── gemini.py
│   │   │   ├── groq.py
│   │   │   └── ollama.py
│   │   ├── rate_limiter.py
│   │   └── schemas.py
│   ├── evaluation/
│   │   ├── datasets.py
│   │   ├── metrics.py
│   │   └── runner.py
│   └── db/
│       ├── models.py
│       └── database.py
├── frontend/
├── tests/
│   ├── test_tools.py
│   ├── test_agent.py
│   ├── test_validation.py
│   └── test_evaluation.py
├── sample_data/            # multiple CSVs across different schemas/domains
├── docs/
│   ├── architecture.md
│   └── evaluation.md
├── .env.example
├── requirements.txt
├── Dockerfile
├── README.md
└── LICENSE
```

## 14. Build order (commit at each step)

1. `data/ingestion.py` + `data/profiling.py` + DuckDB registration — get generalized dataset
   profiling working standalone, tested against at least 3 CSVs with genuinely different schemas
   from `sample_data/` to confirm no hardcoded assumptions leak in.
2. `llm/client.py` + one provider adapter (start with whichever of Gemini/Groq/Ollama you have a
   free key for) + rate limiter + retry/backoff, tested with a trivial structured-output call.
3. `tools/` — implement and unit-test all six tools independently of the agent loop, each tested
   against more than one dataset schema.
4. `agent/state.py`, `agent/prompts.py`, `agent/planner.py` — including the question-to-schema
   mapping step from Section 4, tested against a fixed fake state.
5. `agent/loop.py` + `agent/stopping.py` — wire the full loop, run it end-to-end on two different
   `sample_data/` files, print the event trace to stdout.
6. `api/` (FastAPI) — expose upload/investigate/events endpoints; SSE streaming of loop events.
7. `db/` — persist investigations/observations/hypotheses to SQLite.
8. `frontend/` — Next.js UI consuming the API, including the column-mapping confirmation panel.
9. `evaluation/` — multi-schema synthetic benchmark + metrics + runner, produce
   `docs/evaluation.md` with real numbers from a real run.
10. `docs/architecture.md`, polish README with setup instructions for both LLM providers and both
    deployment targets (Vercel frontend + Render/Railway/Fly backend), and a "free tier limits"
    section documenting the exact rate limits assumed and how they're handled.

## 15. Acceptance criteria for "done"

- Uploading any reasonably clean CSV (tested against at least 3 different schemas/domains) and
  asking a relevant question produces a live event stream, a correct question-to-schema mapping,
  a hypothesis list that narrows over iterations, and a final report whose every claim links to a
  tool call result.
- Switching `LLM_PROVIDER` env var between at least two providers works without code changes.
- Deliberately malformed SQL or a reference to a nonexistent column from a mocked LLM response is
  caught, logged, and does not crash the investigation.
- `python -m app.evaluation.runner` completes across the multi-schema benchmark and writes
  accuracy/efficiency/hallucination metrics to `docs/evaluation.md`.
- README documents free-tier limits for each provider and exactly how the app handles them
  (rate limiting, retry, fallback, caching), and confirms nothing in the stack requires a GPU.

Build this now, following the order in Section 14, committing after each numbered step.
