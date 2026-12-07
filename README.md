# Lens - Data Investigator

Ask a question about a CSV and get a plain-language answer backed by calculations, clickable evidence and an exportable trace. An AI investigator can choose one follow-up; a separately prompted AI critic reviews the evidence and interpretation.

The main answer uses plain language and two-decimal display numbers. Exact figures and statistical methods stay in expandable evidence sections; important cautions stay in the answer.

The published answer is calculated in code. A model cannot invent its numbers or suppress a correct comparison by rejecting it. The app still computes supported answers when an API key is missing or its quota is exhausted.

![Investigation studio](docs/screenshots/studio.png)

## How it works

```mermaid
flowchart TD
    A[CSV + question + optional column choices] --> B[Profile and controlled SQL baseline]
    B --> C{Follow-up needed?}
    C -->|yes, AI available| D[Investigator chooses a typed operation]
    C -->|yes, AI unavailable| E[Bounded local policy]
    D --> F[Validated comparison / association / composition]
    E --> F
    C -->|no| G[Arithmetic checks]
    F --> G
    G --> H[Code builds a readable answer and citations]
    H --> I[Optional independent AI review, advisory]
    I --> J[Answer + findings + evidence + review notes + trace]
```

Simple questions normally use one critic request. Explanatory questions normally use investigator and critic requests. The hard ceiling is three provider attempts including JSON repair. AI review can be mistaken: it is shown separately and cannot rewrite or remove calculated answers. There is no model answer-writing request.

## Supported scope

- Means, medians, totals, record counts, positive-outcome counts, missing counts/percentages and boolean outcome rates, overall or by group. At most 12 groups are displayed, with capped rankings labelled.
- One follow-up: compare another grouping, screen up to five numeric/categorical factors, calculate a Pearson correlation, or calculate a descriptive composition benchmark.
- Full-data calculations on the primary CSV. A composition benchmark compares the observed gap with pooled control-level means weighted by each group's mix; it is not an adjusted causal effect.
- Forecasts, automatic joins, arbitrary row/date filters, regression and significance tests are outside the demo's scope. Unsupported requests are declined before spending quota. Unmatched outcomes ask for a measure.

Column matching is a transparent heuristic. Check the displayed scope or select columns explicitly. No system can promise correct interpretation of every arbitrary question; this project makes its analytical contract and limitations visible.

## Reliability choices

Calculated answers are identical with AI off or an incorrect critic for the tested screenshot questions. Runtime checks withhold inconsistent numerical output. Missing outcomes, tied quartile cutoffs, repeated records, insufficient overlap and circular benchmarks are reported. Possible outcome-derived labels are excluded from explanatory rankings and shown in method notes.

Rate limits and timeouts retain local calculations rather than trigger a retry loop. Provider cooldowns avoid repeated failures. Completed AI reviews are cached for 24 hours, up to 50 entries, keyed by data content, question, selections, models and workflow version. A cache replay uses zero calls. Older reports are labelled as previous-version investigations and need rerunning.

## Stack and code map

FastAPI, DuckDB, SQLite/SQLAlchemy, Pydantic and plain HTML/CSS/JavaScript. No agent framework, frontend build, vector database or local Docker is needed to run it.

| File | Responsibility |
|---|---|
| `app/main.py` | Upload, investigation, streaming, history and export API |
| `app/bounded_workflow.py` | Baseline, one agent decision, follow-up, advisory review and report |
| `app/analytics.py` | Column matching, typed operations, controlled SQL and calculated findings |
| `app/question_scope.py` | Requested statistic and unsupported questions |
| `app/answering.py` | Arithmetic checks and readable cited answers from typed results |
| `app/critic.py` | Independent prompt using claims and cited evidence only |
| `app/llm_client.py`, `app/llm_providers.py` | Provider adapters, schema validation, budgets and usage metrics |
| `app/provider_health.py`, `app/result_cache.py` | Cooldown and expiring versioned cache |
| `app/data.py` | Ingestion, profiles, persisted catalog and content fingerprints |
| `app/tools.py`, `app/sandbox*.py` | Validated registry and bounded isolated workers |
| `frontend/` | Responsive studio, selectors, citations, charts, tables and review notes |

Existing restricted Python, generic read-only SQL, statistics and plotting tools remain tested developer capabilities. The public workflow uses fixed analytical operations and never executes model-generated SQL or Python.

## Run, learn and deploy

Start with [MANUAL_STEPS.md](MANUAL_STEPS.md). It contains exact PowerShell commands, environment values, GitHub steps and the Render deployment procedure. [LEARNING_GUIDE.md](LEARNING_GUIDE.md) provides a one-day code walkthrough and interview explanation. [FREE_TIER_GUIDE.md](FREE_TIER_GUIDE.md) explains quota behavior.

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m eval.screenshot_review
# Optional: uses the configured API with conservative pacing
.\venv\Scripts\python.exe -m eval.screenshot_review --live
```

For a fresh checkout, create a virtual environment and install `requirements-dev.txt`; copy `.env.example` to `.env` only if `.env` does not exist. Keep keys server-side. `LLM_PROVIDER=mock` means real local calculations without model calls, not fabricated results.

The recommended deployment is one Render Free Docker web service serving both API and UI. Your laptop and local Docker can be off after deployment. Render builds the image remotely using `requirements-linux.lock`. Optional Vercel instructions serve only the frontend; Render still runs the backend.

## Verification and limits

Read [the explanation-depth update](eval/results/explained-answer-review/results.md), [the plain-language update](eval/results/plain-language-review/results.md), [the numerical screenshot audit](eval/results/screenshot-review/results.md) and [verification details](docs/verification.md) for actual questions, expected results, live API evidence, browser checks and the Linux container test. Previous evaluation directories are historical evidence for earlier versions.

This is a shared portfolio demo with one investigation at a time, not a private multi-user analytics platform. Use synthetic data. Model-assisted runs send metadata and bounded aggregates to the configured provider. Free hosting may sleep and lose ephemeral uploads/history/cache; provider quotas and account billing rules still apply. It does not guarantee uptime, causal conclusions or universal question accuracy. Ollama is not required.
