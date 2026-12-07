# Manual setup and deployment - plain-language answers with explanations v5.2

The main answer now uses plain language and numbers rounded to two decimal places. Questions asking why, how, or what a comparison means also show a visible plain-language explanation. Simple lookups stay brief. Exact statistical details, supporting findings and review notes remain expandable. Restart, press Ctrl+F5 and run your question again to see the new format; no package, key or environment changes are needed.

The explanation-depth update is described in [eval/results/explained-answer-review/results.md](eval/results/explained-answer-review/results.md).

The screenshot review and repairs are complete. The wording update is in [eval/results/plain-language-review/results.md](eval/results/plain-language-review/results.md). The earlier numerical audit is in [eval/results/screenshot-review/results.md](eval/results/screenshot-review/results.md). Your keys and models were preserved; `MAX_LLM_CALLS` is now 3. No new packages or Ollama installation are needed for your working environment. Restart and hard-refresh before using the changed workflow.

## 1. Restart locally

Stop the old server with Ctrl+C. From Windows PowerShell:

```powershell
Set-Location 'C:\data investigation agent'
# Your current working environment needs no additional packages for this update.
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Use the explicit `venv` Python path. Your global Python installation had different dependencies and did not run the asynchronous tests correctly. If this is a fresh checkout, run `python -m venv venv` first; install dependencies with `.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt`, and copy `.env.example` only if `.env` does not exist.

Open http://localhost:8000 and hard-refresh with Ctrl+F5. Leave the backend URL empty in Settings for this single-service setup.

## 2. Check the provider settings

These settings enable your existing Groq model for both separately prompted AI roles:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=YOUR_EXISTING_KEY
GROQ_MODEL=openai/gpt-oss-20b
CRITIC_ENABLED=true
CRITIC_PROVIDER=
CRITIC_MODEL=
GROQ_MAX_COMPLETION_TOKENS=1024
GROQ_REASONING_EFFORT=low
LLM_MAX_RETRIES=1
LLM_REQUEST_TIMEOUT_SECONDS=12
MAX_LLM_CALLS=3
GROQ_FALLBACK_ENABLED=false
CACHE_ENABLED=true
APP_ACCESS_TOKEN=
ALLOWED_ORIGINS=[]
```

Keep your own model choice if different. `GROQ_FALLBACK_ENABLED=false` disables the older Gemini-to-Groq switching path; Groq is already the main provider when `LLM_PROVIDER=groq`. The bounded workflow keeps calculations when an API is unavailable. It does not rotate API keys or upgrade plans.

`APP_ACCESS_TOKEN` stays blank: no demo password. Keep `.env` private. Restart after configuration changes. A variable set with `$env:LLM_PROVIDER=...` in the current terminal overrides `.env`; `Remove-Item Env:LLM_PROVIDER -ErrorAction SilentlyContinue` removes that terminal override, allowing the file setting to apply.

## 3. Try the demo

The new workflow version invalidates earlier cached results; old history is retained. All five sample datasets (Ecommerce, Support, Students, Churn, Traffic) are available in the UI.

The report starts with Your answer: a complete natural-language answer built directly from calculations and per-sentence evidence links. The AI critic adds advisory comments; an incorrect rejection cannot remove measured facts. Findings follow, while raw tables and method notes are expandable. Old reports are labelled Previous version report and must be rerun. They are preserved for history, but are not reused as current answers.

A normal run uses one critic request for a direct summary or two requests for an explanatory question (investigator + critic). Three attempts is the hard maximum including JSON repair. There is no model answer-writing request. The two roles may use the same model through separate prompts; critic feedback is not a guarantee of correctness.

1. Choose Ecommerce, then Start investigation. Expected scope: `total_amount` by `region`.
2. Try `What is the total total_amount by region? Which region contributes the most?` Confirm all five regional totals, North at 106,188.36 and its 31.79% share of the 334,011.09 overall total.
3. The Calculated answer badge identifies the answer source. Read the note for whether AI review ran; click an evidence link and inspect Activity for advisory critic verdicts.
4. Repeat the same investigation: a reviewed cached result should use zero API calls.
5. Uncheck Enable AI investigator and critic: the same calculations should work without quota. You can explicitly choose the measure, group and composition control under Choose analysis columns.
6. Download the report or JSON trace if you want to retain it.

The comparison uses all rows in the primary CSV. Dates, filters and arbitrary causal questions are not interpreted as unrestricted queries. Use explicit columns and read the scope/limitations.

## 4. Optional verification

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m eval.screenshot_review
# One opt-in live check; consumes API quota unless cached:
.\venv\Scripts\python.exe -m scripts.check_live --allow-network
```

The default screenshot evaluation recomputes reference statistics from the CSVs and does not contact an API. The regression tests also inject failures and incorrect critic verdicts. No Docker is needed for these commands. The live check and a Linux container smoke test have already been run; see `docs/verification.md`.

## 5. Put the code on GitHub

Create an empty GitHub repository. Before pushing, run:

```powershell
git status --short
git ls-files .env
git remote -v
```

The `.env` command must print nothing. Add your repository as `origin` only if a remote is not already configured, then push your current branch:

```powershell
git remote add origin https://github.com/YOUR_USERNAME/lens-data-investigator.git
git push -u origin HEAD
```

Use your actual username/repository URL and authenticate when prompted. Do not upload your API key, runtime databases or virtual environment. No remote repository or deployment has been created by the local checks.

## 6. Deploy independently of your laptop

1. Sign in at https://render.com and connect the GitHub repository.
2. Choose New > Blueprint, select the repository/current branch and root `render.yaml`.
3. Confirm the service is on the Free plan. The blueprint creates one Docker web service. It needs no paid disk, database or worker.
4. Deploy. Render builds the image remotely using requirements-linux.lock; local Docker can stay off. Commit the lock file and current Dockerfile before pushing.
5. In the service's Environment settings, change `LLM_PROVIDER` from `mock` to `groq`. Enter `GROQ_API_KEY` privately and `GROQ_MODEL` using your model choice. Keep `CRITIC_ENABLED=true`, `CRITIC_PROVIDER`/`CRITIC_MODEL` blank, and `APP_ACCESS_TOKEN` blank. Operational settings are in the blueprint; add `GROQ_REASONING_EFFORT=low` if desired.
6. Save/redeploy. Open the supplied HTTPS Render URL. Leave the UI's Backend URL empty because API and UI run together.
7. Test a sample from another device, inspect its status/citations, and test again after turning your laptop off. Visitors need only the URL and browser.

You must enter the cloud API key separately: your local `.env` is deliberately excluded from the image. Without a configured key, local calculations still work on the cloud service.

Render's free service sleeps after 15 idle minutes and can take about a minute to wake. Its uploads, SQLite history, traces and cache are ephemeral and can disappear on restart/spin-down. Hosting and provider quotas still apply. Keep the service on the Free plan and check account billing/usage; code cannot guarantee your account will never incur charges if paid billing or overages are enabled. See [Render free limits](https://render.com/docs/free) and [compute resources](https://render.com/docs/compute-plans).

This is an open, shared portfolio demo with one investigation at a time. Use synthetic/sample CSVs. A busy service returns a clear retry message. Free services do not provide guaranteed continuous availability.

## 7. Optional Vercel frontend

The Render URL already serves the complete project; this step is optional.

1. Set `apiBase` in `frontend/config.js` to your actual Render HTTPS URL, commit and push.
2. Import the repository into Vercel, set Root Directory to `frontend`, framework to Other, and use the existing `vercel.json` with no build step.
3. Set `ALLOWED_ORIGINS` on Render to a JSON list containing your exact Vercel origin, for example `["https://your-project.vercel.app"]`; redeploy Render.
4. Open the Vercel URL and run a sample. Do not put provider keys in frontend files or Vercel public variables.

Vercel hosts the UI; Render still runs the calculations and optional model requests. Both work independently of your laptop. The manual account linking, repository push and publication are your remaining deployment actions.

## Five final sample checks

Use [DEPLOYMENT_CHECKS.md](DEPLOYMENT_CHECKS.md) for one question per built-in dataset and its expected numbers, explanation and limitations.
