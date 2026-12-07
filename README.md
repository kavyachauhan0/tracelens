# TraceLens

**An agentic CSV investigator with reproducible calculations and traceable answers.**

Upload a CSV, ask a question, and get a direct answer with supporting findings, explanations and links to the calculations. An AI investigator chooses a bounded follow-up when needed; a separately prompted critic reviews the evidence. Published numbers come from controlled calculations, so an unavailable API or incorrect critic verdict cannot rewrite them.

![TraceLens investigation studio](docs/screenshots/report.png)

## What it does

- Calculates averages, medians, totals, counts, missing-value percentages and yes/no outcome rates.
- Compares groups, checks up to five candidate factors, and examines descriptive composition differences.
- Gives short answers to lookups and visible plain-language explanations for more complex questions.
- Shows exact tables, tool inputs, review notes and downloadable reports/JSON traces.
- Keeps supported calculations available without an API key; caches completed AI reviews and bounds provider usage.

Five synthetic samples are included: ecommerce, student grades, support tickets, subscription churn and website traffic.

## How it works

```mermaid
flowchart LR
    A[CSV and question] --> B[Profile and SQL baseline]
    B --> C[Optional investigator decision]
    C --> D[One validated follow-up]
    D --> E[Arithmetic checks and cited answer]
    E --> F[Optional advisory critic]
    F --> G[Answer, evidence and trace]
```

The investigator chooses an operation through a Pydantic schema; it never generates executable SQL or Python. The tool layer validates columns and runs controlled analysis. Code builds the answer from those results. The critic receives claims and cited evidence in a separate context; its feedback is advisory because language models can misjudge valid calculations.

Simple AI-assisted questions normally use one critic request. Follow-up questions normally use investigator and critic requests. A shared maximum of three attempts includes JSON repair. Timeouts, cooldowns, local fallback and a content-keyed cache limit repeated provider work. The two roles can use the same model with different prompts.

## Run locally

Python 3.12 or 3.13 is recommended. From a fresh checkout in PowerShell:

```powershell
git clone https://github.com/kavyachauhan0/tracelens.git
cd tracelens
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open **http://localhost:8000**. On an existing checkout, keep your `.env` instead of copying over it. The default `LLM_PROVIDER=mock` uses real local calculations with zero model calls. To enable both AI roles, set these values in the server's `.env` and restart:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_key_here
GROQ_MODEL=openai/gpt-oss-20b
CRITIC_ENABLED=true
```

Blank critic provider/model settings reuse the investigator's provider/model through a separate prompt. API limits still apply. Never put the key in frontend files or commit `.env`.

## Try it

Load Ecommerce and ask:

> What is the total total_amount by region? Which region contributes the most?

The sample total is **334,011.09**. North contributes **106,188.36**, about **31.79%**. Open an evidence link to inspect the calculation. Other sample checks: 139/500 missing support resolution times (27.8%), 159/700 churned subscriptions (22.71%), and Paid Ads with average conversions of 125.22.

## Tests and evaluation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m eval.screenshot_review
```

Tests cover analytical results, input validation, wrong critic verdicts, API failures, cache behavior, streaming/history and isolated tool execution. The question evaluation checks results against independent Python CSV/statistics calculations and verifies evidence references. Generated results go to ignored `data/evaluations/`.

The full regression suite passed 193 tests after the release cleanup. See the [checked sample results](eval/results/current-summary.json). These checks cover the supported workflow; they are not a universal accuracy benchmark.

## Stack and structure

**FastAPI | DuckDB | SQLite/SQLAlchemy | Pydantic | Groq/Gemini adapters | HTML/CSS/JavaScript**

| Location | Purpose |
|---|---|
| `app/main.py` | Uploads, investigations, SSE progress, history and exports |
| `app/bounded_workflow.py` | Baseline, one follow-up, review and report |
| `app/analytics.py`, `app/answering.py` | Controlled calculations, checks and explanations |
| `app/critic.py`, `app/llm_client.py` | Separate review context and bounded model requests |
| `app/data.py`, `app/tools.py`, `app/sandbox*.py` | Ingestion, typed tools and isolated workers |
| `frontend/`, `tests/`, `eval/` | Browser UI, regression tests and reference evaluation |

## Deploy and boundaries

The API serves the frontend, so one Render Docker web service is enough. The image uses `requirements-linux.lock`; your laptop and local Docker can be off after deployment. Connect this repository to Render as a Blueprint using the root `render.yaml`. The service starts with `LLM_PROVIDER=mock`; add `GROQ_API_KEY`, `GROQ_MODEL` and `LLM_PROVIDER=groq` privately in the hosting environment to enable AI assistance. Keep the UI Backend URL empty when it runs with this API.

This is a shared portfolio demo with one investigation at a time. Use synthetic data. It analyses the primary CSV and does not perform automatic joins, question-driven row/date filtering, forecasting or causal inference. Column matching is a heuristic; explicit column selections are available. AI-assisted runs send metadata and bounded aggregates to the provider. Free hosting can sleep and lose temporary uploads/history/cache; provider quotas and account billing rules still apply.

[Architecture](docs/architecture.md) | [MIT license](LICENSE)
