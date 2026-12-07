# Lens - Data Investigator

Ask a question about a CSV and get a plain-language answer, backed by calculated findings and clickable evidence. An AI investigator chooses one follow-up from the real baseline results; a separately prompted critic checks the computed findings.

The default workflow is deliberately small enough to explain in an interview and use with a free API quota. Calculations and report generation work without an API key.

![Investigation studio](docs/screenshots/studio.png)

## How it works

```mermaid
flowchart TD
    A[CSV + question + optional column choices] --> B[DuckDB profile and validated baseline]
    B --> C{AI available?}
    C -->|yes| D[Investigator chooses one follow-up]
    C -->|no| E[Local bounded policy]
    D --> F[Validated comparison / composition / correlation]
    E --> F
    F --> G[Code formats claims from actual numbers]
    G --> N[Investigator writes a cited natural-language answer]
    N --> H{Independent critic available?}
    H -->|yes| I[Accept / reject / needs more evidence]
    H -->|no| J[Clearly labelled local findings]
    I --> K[Measurements + findings + review labels + trace]
    J --> K
```

A reviewed result for the same uploaded dataset, question and selections is cached for 24 hours, up to 50 entries. Changing the CSV content invalidates the cache. Cache replays are marked and use zero model calls.

## Scope

- Mean, median, totals, record/positive-outcome counts, missing-value counts/percentages, binary outcome rates, ranges and finite sample counts, overall and by group; at most 12 displayed groups.
- One bounded follow-up: screen up to five candidate factors, compare another grouping, calculate a correlation, or check a descriptive composition benchmark. Broad factor questions cannot stop at unrelated group averages.
- Two separate AI roles, normally **two or three requests total**, with a shared hard maximum of four provider attempts including JSON repair. There are no automatic quota retry loops in this workflow.
- Rate limits, missing keys, timeouts and invalid model output retain local measurements. Unsupported forecasts/filters make no model calls; ambiguous outcomes ask for a measure. Composition overlap and possible outcome-label leakage receive explicit warnings. Local-only results are explicitly labelled and do not claim AI review.
- Rejected or pending critic findings are marked separately from accepted findings. Raw measurements remain available for inspection.
- Full-data aggregates over the primary CSV. Automatic joins, date filtering, forecasting and causal discovery are outside this workflow. Check the displayed scope; column selection is a transparent heuristic, not general language understanding.

## Stack and code map

FastAPI, DuckDB, SQLite/SQLAlchemy, Pydantic and plain HTML/CSS/JavaScript. No agent framework, frontend build, vector database or local Docker is required to run it.

| File | Responsibility |
|---|---|
| `app/main.py` | Upload, investigation, streaming, history and export API |
| `app/bounded_workflow.py` | Baseline, one agent decision, follow-up, critic and report |
| `app/analytics.py` | Column matching, typed operations, controlled SQL, numeric claim formatting |
| `app/question_scope.py` | Explicit supported summaries, unsupported requests and statistic selection |
| `app/answering.py` | Question-focused answer drafting, fact references, numeric checks and local narration |
| `app/critic.py` | Independent review using claims and cited evidence only |
| `app/llm_client.py`, `app/llm_providers.py` | Provider adapters, JSON validation, request metrics and repair |
| `app/provider_health.py`, `app/result_cache.py` | Provider cooldown and expiring reviewed-result cache |
| `app/data.py` | Ingestion, profiles, persisted catalog and content fingerprints |
| `app/tools.py`, `app/sandbox*.py` | Validated registry, bounded isolated SQL and restricted Python |
| `frontend/` | Responsive studio, column selectors, charts, tables, citations and AI status |

The existing SQL, restricted Python, statistics and plotting tools remain available for development. The public bounded workflow uses controlled analysis operations rather than model-generated code. It leads with the reviewed natural-language answer, followed by its supporting findings. Raw tables are expandable; the model does not get to invent new numbers. The previous open-ended workflow and its evaluations are retained in Git history and historical result directories.

## Run and deploy

Follow [MANUAL_STEPS.md](MANUAL_STEPS.md) for exact Windows commands and cloud deployment. [FREE_TIER_GUIDE.md](FREE_TIER_GUIDE.md) explains the quota behavior. [LEARNING_GUIDE.md](LEARNING_GUIDE.md) is the one-day study plan.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://localhost:8000. No key is required for local calculations. To enable the two AI roles, set `LLM_PROVIDER=groq` and your existing key/model in `.env`. A blank `CRITIC_PROVIDER` and `CRITIC_MODEL` reuse the investigator's provider/model with a separate prompt. No password is required when `APP_ACCESS_TOKEN` is blank.

## Verification

See [the current verification record](docs/verification.md) and [the live integration evidence](eval/results/release-audit/results.md). The release audit passed 168 regression tests, 15 offline question cases and nine final live Groq cases across all five datasets. See the numerical checks, actual answers, issues repaired and limits in the [release audit](eval/results/release-audit/results.md). Earlier workflow results are archived separately. These are individual integration checks, not a general accuracy or uptime guarantee.

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m eval.release_review
# Optional: one live run consuming your configured API quota
.\venv\Scripts\python.exe -m scripts.check_live --allow-network
```

The reliability evaluation checks actual arithmetic against independent Python calculations and injected quota failures. Older ablation results concern the earlier workflow; they do not establish accuracy gains for this version.

## Deployment boundaries

The simplest deployment is one free Render Docker web service serving both API and UI. The Docker image uses the tested Linux dependency lock. Render builds Docker in the cloud: your laptop and local Docker can be off. Vercel can optionally host the static UI; it still needs the backend. No hosting resources have been published by the local verification.

Free APIs retain quotas. Free hosting can sleep, restart and lose ephemeral history/cache/uploads. A local fallback preserves analysis when the model is unavailable; it cannot preserve a server that is down. Public history is shared: use sample or synthetic data. Model-assisted runs send column metadata and bounded aggregated results to your configured provider. Ollama has not been added.
