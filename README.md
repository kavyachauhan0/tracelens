# TraceLens

**An agentic AI app that turns CSV questions into clear, evidence-backed answers.**

[Try the live demo](https://tracelens-rkqi.onrender.com/) ? [Architecture](docs/architecture.md)

Upload a CSV or choose a sample dataset, ask a question in plain English, and explore the answer alongside the calculations that support it. TraceLens combines an AI investigator and a separate critic role with reproducible data analysis.

![TraceLens investigation studio](docs/screenshots/report.png)

## What it does

- Answers questions about averages, totals, counts, missing data and yes/no outcome rates.
- Compares groups and explores how recorded factors relate to an outcome.
- Explains results in plain language, with links to supporting tables and findings.
- Streams investigation progress and provides history, report exports and JSON traces.
- Includes five sample datasets: ecommerce, student grades, support tickets, subscription churn and website traffic.

**Try this:** Load Ecommerce and ask, ?What is the total total_amount by region? Which region contributes the most??

## Main workflow

1. **Understand the data:** Profile the CSV and match the question to relevant columns and a supported calculation.
2. **Calculate a baseline:** Run validated SQL to compute the requested summary or comparison.
3. **Investigate:** When needed, the AI investigator selects one follow-up analysis through a typed schema.
4. **Build the answer:** Code checks the calculations and creates an explanation linked to the evidence.
5. **Review:** A separately prompted AI critic reviews the findings and interpretation. Its feedback is visible and advisory.

The models choose and review analysis; numerical answers come from controlled calculations. Groq is the primary provider, with Gemini configured as fallback for both roles. The roles use separate prompts and can use the same model.

Caching, provider cooldowns and a shared three-attempt limit keep API usage bounded. If AI is unavailable, supported calculations and a local follow-up policy remain available, and the report identifies the AI status.

## Tech stack

| Area | Technologies |
|---|---|
| Backend | Python, FastAPI, Pydantic |
| Data analysis | DuckDB, SQL |
| AI integration | Groq API, Gemini API, structured output validation |
| Persistence | SQLite, SQLAlchemy |
| Frontend | HTML, CSS, JavaScript, Server-Sent Events (SSE) |
| Testing and deployment | pytest, Docker, Render |

## Run locally

Requires Python 3.12 or 3.13. From PowerShell:

```powershell
git clone https://github.com/kavyachauhan0/tracelens.git
cd tracelens
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Add your Groq and optional Gemini keys to `.env` for AI assistance. Keep existing `.env` files when updating a checkout; never commit API keys. Set `LLM_PROVIDER=mock` for local calculations without model calls.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open **http://localhost:8000**. The frontend and API run together.

## Validation

The regression suite passed **208 tests**, covering calculations, evidence references, API failures, provider routing, caching and HTTP/SSE behavior. Question evaluations compare results with independent Python reference calculations.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## Demo scope

This is a shared portfolio demo for descriptive analysis of one primary CSV. It does not forecast future values, establish causation, automatically join files or apply question-driven date/row filters. Use the included samples or non-sensitive data; AI-assisted runs send metadata and bounded analysis results to providers.

Hosted on Render using the repository's Docker configuration. Free hosting may take time to wake up, and uploads/history are temporary. Provider quotas still apply.

[MIT License](LICENSE)
