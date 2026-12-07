# Lens — Data Investigation Agent

A small, inspectable agent that investigates uploaded CSVs: it chooses analyses, observes actual results, revises hypotheses, and submits cited claims to an independent critic.

**For free API use, start with [FREE_TIER_GUIDE.md](FREE_TIER_GUIDE.md).** For general setup and hosting, see [MANUAL_STEPS.md](MANUAL_STEPS.md). It contains local setup, free hosting, API-key setup, evaluation commands, and a demo checklist. [LEARNING_GUIDE.md](LEARNING_GUIDE.md) explains the project in a one-day study plan. The original findings are in [AUDIT.md](AUDIT.md).

![Lens investigation studio](docs/screenshots/studio.png)

## What makes it agentic

A real provider selects each next action from the current question, profiles, hypotheses, feedback and **all previous bounded tool results**. It can call a tool, revise/refute a hypothesis, or finish. A bad query is returned as an observation, so the next decision can repair it. The critic receives only claims and their cited evidence, with a fresh prompt and no investigation conversation.

```mermaid
flowchart TD
    A[Upload CSVs + ask a question] --> B[DuckDB profiles]
    B --> C[Investigator: choose next action]
    C -->|tool call| D[Validated tool registry]
    D --> E[Scoped SQL / restricted Python / statistics / charts]
    E -->|results or errors + step IDs| C
    C -->|revise hypothesis with citations| C
    C -->|finish with draft claims| F[Validate evidence IDs]
    F --> G{Critic enabled?}
    G -->|yes| H[Independent batch critic]
    H -->|needs evidence: bounded follow-up| C
    H -->|accept only| I[Cited report]
    G -->|no| I
    C -->|time / step / call / error limit| J[Inconclusive report]
    D -.-> T[JSON trace + live SSE + SQLite history]
    H -.-> T
    I -.-> T
```

## Deliberately small stack

Python/FastAPI, DuckDB for uploaded tables, SQLite/SQLAlchemy for history, Pydantic for contracts, and plain HTML/CSS/JavaScript. No agent framework, queue, vector database, frontend build tool, or paid service is required. Provider calls use Gemini or Groq with bounded retries, provider-directed cooldowns, compact prompts, schema repair and optional Gemini → Groq fallback. Model names remain configurable.

| File | Responsibility |
|---|---|
| `app/agent_engine.py` | Prompts, next-action loop, explicit budgets, hypothesis revisions and report citation filtering |
| `app/critic.py` | Independent, batched claim review with accept/reject/needs-more-evidence verdicts |
| `app/tools.py` | Pydantic tool contracts, registry, statistics and plotting |
| `app/sandbox.py`, `app/sandbox_worker.py` | Child-process boundary, scoped snapshots, restricted Python and limits |
| `app/data.py` | CSV ingestion, persisted dataset catalog and schema-derived column profiles |
| `app/llm_schemas.py`, `app/agent_state.py` | Typed decisions, observations, claims and investigation state |
| `app/llm_client.py`, `app/llm_providers.py` | Provider adapters, free-tier cooldowns, fallback, JSON validation, output/request budgets and token counters |
| `app/prompt_context.py` | Smaller schema/profile views and lossless SQL row compaction for free APIs |
| `app/main.py`, `app/db.py` | Upload/start/SSE/history/export endpoints and persistence |
| `frontend/` | Responsive studio, result tables, charts, citations, hypotheses, critic reviews and downloads |
| `eval/` | Synthetic ground truth, ON/OFF ablations, actual results and traces |

## Run locally

Requires Python 3.12 or 3.13. On Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
# Copy only if .env does not already exist:
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$env:LLM_PROVIDER='mock'
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open <http://localhost:8000>. Choose a sample, start an investigation, then click a finding's `s1` citation to inspect its values and exact tool input. You can upload up to four CSVs; the first is primary and all selected tables are available for explicit joins. Join keys and join multiplicity are the investigator's responsibility, not automatically inferred.

**Demo mode is scripted, not an autonomous LLM.** It compares up to two dimensions and constructs descriptions from computed values. Real providers use the same loop and tools but choose actions from the evidence. No model response is silently replaced by mock output when a real provider fails.

For real investigation, configure a free provider key in `.env`, set `LLM_PROVIDER=groq` or `gemini`, and restart. `CRITIC_ENABLED=true` is the default. Optional `CRITIC_PROVIDER` and `CRITIC_MODEL` select another provider/model. Keys stay server-side. Profiles and bounded tool results, which can include actual values, are sent to the configured provider; use non-sensitive demo data.

## Tool boundaries and evidence

- `describe_data` and the compatible `inspect_dataset` return schema profiles.
- `run_sql` runs one read-only SELECT/WITH against private snapshots of only the selected tables. DuckDB external access and extension loading are disabled. The subprocess has a wall timeout, a memory limit, and output/row caps.
- `run_python` accepts a **restricted Python subset**, not arbitrary Python/pandas. `data['column']` is an immutable tuple. Comprehensions, arithmetic, approved builtins and selected `math`/`statistics` functions are allowed. Assign a JSON-compatible value to `result`. General attributes, arbitrary imports, loops, classes, mutation, dynamic calls, filesystem and network APIs are unavailable.
- Existing `run_analysis` and `generate_plot` remain available. Analytical queries use the isolated SQL path; fixed trusted statistics/plotting code runs in the service. Correlation and anomalies use at most 5,000 values; group comparisons return the top 20 groups and charts the first 500 groups. The trace reports caps/sampling.
- Every displayed finding comes from a canonical claim with successful analytical step IDs. Failed queries, empty results, profile calls and plots cannot serve as analytical evidence. Tool success never automatically supports a hypothesis. Only an explicit cited revision can change its status.
- With the critic enabled, only accepted claims are retained. Missing/invalid reviews withhold claims. Follow-up is limited, rejected claims are removed, and analysis limits produce an explicitly inconclusive report that retains accepted cited partial findings, using reserved report/critic calls. No new analysis or speculative claims are added at the boundary.

Citations guarantee provenance, not truth. The model can still misread numbers or overlook a confounder; the critic reduces opportunities for this but does not prove causality. The displayed confidence labels are conservative categories, not calibrated probabilities. A supported hypothesis means the investigator judged the cited evidence supportive; it is not an independently proven causal fact.

## Tests and evaluation

```powershell
New-Item -ItemType Directory -Force .test_runs | Out-Null
.\venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test_runs/check
.\venv\Scripts\python.exe -m eval.ablation --provider mock --repeats 2
# Opt-in real-provider experiment, consumes free-tier quota:
.\venv\Scripts\python.exe -m eval.ablation --provider groq --allow-network --repeats 1 --output eval/results/groq
```

The synthetic cases cover sales, activity, operations, a confounded factor, a tiny segment and a null dataset. [Actual ablation results](eval/results/mock/results.md) include per-run CSV metrics, summary CSV, and all traces. The evaluator never supplies ground truth to the investigator or uses an LLM judge.

Actual offline results (2 repeats × 6 cases per setting):

| Critic | Runs | Planted-factor recovery | Repeat SD | False causal claims / all claims | Causal claims | Mean steps | Mean provider attempts |
|---|---:|---:|---:|---:|---:|---:|---:|
| OFF | 12 | 33.3% | 0.000 | 0.0% | 0 | 3.00 | 6.00 |
| ON | 12 | 33.3% | 0.000 | 0.0% | 0 | 3.00 | 7.00 |

This is a **mock structural benchmark**, not real-model accuracy. The critic did not improve these results and added one batch request per run. Factor recovery requires an exact structured factor and planted segment match; it does not prove causal identification. False-conclusion scoring only catches wrong/null causal-factor claims; it misses some wrong associations and number mismatches. Zero causal claims makes the false-causal-claim metric trivially zero. Those limitations are documented beside the generated table. A [live Gemini integration check](eval/results/live-smoke/results.md) now passes on a simple six-row comparison; this is not a real-model quality ablation.

The older `python -m app.evaluation` sample-file smoke benchmark remains available. Its word-overlap/keyword metrics are legacy proxies; prefer the planted-data ablation for comparisons.

Latest local verification: **137 offline tests passed**, plus a headless Chromium UI check, one successful live Gemini investigation, and a network-disabled Docker smoke check under 512 MB / one CPU. The Docker check exercises HTTP/SSE/history/trace plus SQL and restricted Python workers. See [verification details](docs/verification.md).

## Free deployment and practical limits

Use the included `render.yaml` for a single **Render free web service**. The Docker image runs as an unprivileged user, excludes `.env` and local data, and uses the hosting `PORT`. The public demo requires no password (`APP_ACCESS_TOKEN` is empty). No paid database or extra service is needed. Optional Vercel static frontend configuration lives in `frontend/vercel.json`; instructions are in [MANUAL_STEPS.md](MANUAL_STEPS.md).

Render's free service sleeps after 15 idle minutes and uses ephemeral storage. Uploads and history disappear on restart/redeploy/spindown; download the trace and report before leaving. Free plans have quotas and are suitable for a portfolio demo, not an uptime promise. See [Render's current free-tier documentation](https://render.com/docs/free). Vertex AI is not required for this project.

The application intentionally supports **one active investigation and one server worker**. It is a shared portfolio workspace, not a multi-user product. It has bounded uploads and retained histories, with no password required for the public demo and no per-user authorization, distributed jobs, or durable free cloud storage. The restricted-language sandbox is not a general-purpose hostile-code hosting platform; Linux adds CPU/address-space limits, while Windows relies on language validation and the parent wall timeout. Do not remove the AST restrictions to run arbitrary generated code.

A [budget-exhaustion regression](eval/results/budget-regression/results.md) documents the fix for empty reports after successful analyses. The exact live retest reached the configured Gemini project's free daily quota, so a new real-model report could not be verified in that retest.


Free Groq recovery was checked with actual provider calls on 2026-12-07. A descriptive regional comparison finished in **54.78 seconds**, including a **45-second cooldown**, with five accepted cited findings. The original explanatory order-mix question produced three accepted **partial** findings in **148.64 seconds**, with unsupported explanations withheld. These individual checks do not establish general accuracy. Actual traces and token/wait metrics are in [Groq free-tier results](eval/results/groq-free-tier/results.md).

The default free-tier budgets are six planning actions, four analytical tool calls, 16 shared provider attempts and a six-minute total timeout. Temporary per-minute limits now pause/resume visibly; daily exhaustion stops with an actionable message. Full original results remain in the trace. The model receives all analytical values in compact row arrays, and the critic sees each cited evidence step once. The public demo still has one active investigation and shared finite API quotas; no paid upgrade or additional API key is required for cooldown recovery.
