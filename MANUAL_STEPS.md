# Manual steps — run and deploy Lens

Everything you need to do yourself is collected here. For the shortest path using the live-tested Gemini configuration, follow [DEPLOY_TRACELENS.md](DEPLOY_TRACELENS.md). The application code and offline evaluation are already implemented. Use demo mode first, then connect a real free-tier model.

## 1. Replace the old API keys

The original `.env.example` contained credentials. It now contains placeholders. Revoke/regenerate those old keys in the corresponding provider dashboards before using them or publishing this repository. Do not paste keys into source code, chat, screenshots, or `frontend/config.js`.

- Groq keys: <https://console.groq.com/keys>
- Gemini keys: <https://aistudio.google.com/apikey>

A provider's free tier is quota-limited. Do not enable paid billing for this project. Model availability and limits can change; check [Groq models](https://console.groq.com/docs/models) or [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) before selecting a model. Existing configured model names remain editable rather than hidden in code.

## 2. Start the local demo (PowerShell)

Open a terminal in `C:\data investigation agent`. Python 3.12 or 3.13 is recommended. If `venv` already exists, use it; otherwise create it:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

Keep your existing `.env`. If you do not have one, copy the safe template:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

For a zero-key, offline demo, override the provider in this terminal:

```powershell
$env:LLM_PROVIDER='mock'
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open <http://localhost:8000>. Click **Ecommerce**, then **Start investigation**. Explore:

1. **Activity**: decisions, hypothesis statuses, tool errors and critic verdicts.
2. **Evidence**: actual tables, group-mean charts, and exact tool inputs.
3. **Report**: findings, confidence and limitations. Click `s1` to jump to its evidence.
4. **Download JSON trace** and **Export report**.
5. **History** to reopen a completed run, including on mobile.

Demo mode deliberately uses a deterministic policy; it is not LLM reasoning. The interface labels it accordingly.

Press Ctrl+C in the terminal to stop the server.

## 3. Connect a real free provider

Edit `.env` yourself:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_new_free_tier_key
GROQ_MODEL=openai/gpt-oss-20b
CRITIC_ENABLED=true
```

The model name above is the existing project default, not a promise of future availability. Change it to a model shown in your provider account if needed. For Gemini instead, use `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, and `GEMINI_MODEL`. Optional `GROQ_FALLBACK_ENABLED=true` with a Groq key enables fallback from Gemini after retries.

Environment variables override `.env`. Remove the local demo override before restarting:

```powershell
Remove-Item Env:LLM_PROVIDER -ErrorAction SilentlyContinue
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The badge should show your real provider. Use the same CSV and question, then inspect which tools it chose. A failed request remains a visible failure; the app never silently switches to mock mode.

To review with a different provider/model, set these optional values in `.env` and restart:

```dotenv
CRITIC_PROVIDER=gemini
CRITIC_MODEL=your_available_free_model
GEMINI_API_KEY=your_new_free_tier_key
```

Leave those optional fields empty to use the investigator's provider/model. The critic still gets a separate prompt and no investigation conversation. Set `CRITIC_ENABLED=false` only when comparing behavior without it.

## 4. Run the checks and ablation

Use a fresh path for `--basetemp` each time if your Windows user cannot clean an earlier pytest directory:

```powershell
New-Item -ItemType Directory -Force .test_runs | Out-Null
.\venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test_runs/my-check
.\venv\Scripts\python.exe -m eval.ablation --provider mock --repeats 2
```

Actual results are written to `eval/results/mock/results.md`, `summary.csv`, `runs.csv`, generated CSV datasets and `traces/*.json`. The checked-in mock table is a structural baseline, not real-model performance.

After configuring a free real key, opt into an actual model evaluation:

```powershell
.\venv\Scripts\python.exe -m eval.ablation --provider groq --allow-network --repeats 1 --output eval/results/groq
```

One full repeat runs 12 investigations (6 cases × critic ON/OFF), often around 70–100 provider requests plus retries. Free-tier limits may interrupt runs. Start with one repeat; use `--repeats 2` only if your quota allows it. Keep failures in the results. Do not replace the mock table with a claimed model score until you have actually run it and inspected the traces. Compare the metric definitions and caveats in `results.md`; they are limited deterministic proxies.

## 5. Publish the repository to GitHub

Create an empty GitHub repository. This workspace originally had no Git history; check `git status` and `git log` to see the implementation commits created during this repair. If you are using a copied folder without `.git`, initialize it first with `git init`, then stage the project and commit it.

Before any push:

```powershell
git status --short
git ls-files .env
```

The second command must print **nothing**. `.env`, `venv/`, runtime uploads/databases and `.test_runs/` are ignored. Review `.env.example` to ensure only placeholders remain. Then connect your own empty repository:

```powershell
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

If `origin` already exists, inspect it with `git remote -v`; use your intended repository instead of adding a second remote blindly. No repository was published from this repair session.

## 6. Deploy one free Render service (recommended)

This keeps the frontend, API, live stream and local databases in one service. You do not need Vercel, Vertex AI, a paid database, or a credit-card-backed cloud project for the chosen architecture.

1. Sign in to <https://render.com> and connect your GitHub repository.
2. Choose **New → Blueprint**, select the repository and let Render read `render.yaml`.
3. Confirm **Free** is selected for the web service. Create only that free web service. Do not add a paid disk, database, worker or upgraded plan.
4. Deploy. Render uses the included Dockerfile and health check.
5. In the service's Environment settings, view the generated `APP_ACCESS_TOKEN`. Open the deployed URL, choose **Settings**, and enter that value as the demo access password. You can set a memorable shared demo password instead; keep it in Render's environment, never in frontend files.
6. The default deployment uses `LLM_PROVIDER=mock`. To enable the real agent, add your new free-tier provider key and available model in Render's environment, and change `LLM_PROVIDER`. Keep `CRITIC_ENABLED=true`. Save/redeploy.
7. Test one sample, verify the final report, click citations, download the trace, and check history.

**Free-host limits:** Render sleeps after 15 idle minutes and may take roughly a minute to wake. Filesystem storage is ephemeral: uploaded datasets, SQLite history and traces can disappear on restart, redeploy or spindown. Download your demonstration artifacts. Monthly free hours, build minutes and bandwidth are limited. Check [Render's current free plan](https://render.com/docs/free) and [first deployment guide](https://render.com/docs/your-first-deploy); remain on the free plan. The free plan is intended for demos, not production uptime.

Use one Uvicorn worker. Multiple workers or replicas would split in-memory events and active-run state. The app deliberately allows one active investigation to bound resource and API use. This is a shared demonstration workspace; visitors using the same password share history. Use synthetic/sample data only.

## 7. Optional: Vercel frontend + Render backend

Do this only if you specifically want a separate Vercel URL. It adds configuration, not additional agent capabilities.

1. Deploy the backend on Render using step 6.
2. Set `apiBase` in `frontend/config.js` to your actual Render HTTPS URL, e.g. `https://YOUR-SERVICE.onrender.com`. Never put a key or password there. Commit/push that change.
3. In Vercel, import the repository, choose the **Hobby** plan and set **Root Directory** to `frontend`. Framework: **Other**. There is no build command or dependency installation. `frontend/vercel.json` publishes the static files.
4. In Render, set `ALLOWED_ORIGINS` to a JSON array containing your exact Vercel origin, e.g. `["https://YOUR-PROJECT.vercel.app"]`, then restart/redeploy the backend. Include any explicitly needed preview origin individually; do not use a wildcard with a shared password.
5. Open the Vercel site, enter the demo password in **Settings**, and run a sample. If cross-origin requests fail, verify the exact HTTPS origins and the `X-Access-Token` header permission.

The frontend can also override the backend address through Settings. The optional Vercel deployment is static; it does not host the Python agent. See [Vercel Hobby plan documentation](https://vercel.com/docs/plans/hobby).

## 8. Optional Docker check

Only if Docker is installed and running:

```powershell
docker build -t lens .
docker run --rm -p 8000:8000 --env-file .env -e LLM_PROVIDER=mock lens
```

The image build and a local container smoke check now pass. The container was tested with 512 MB RAM, one CPU and external networking disabled. To repeat that offline check after building the image:

```powershell
Get-Content -Raw scripts/check_deployment.py | docker run --rm --memory=512m --cpus=1 --network=none -i lens python -
```

This temporary check starts and stops its own server and sends no provider requests. The hosted Render deployment still needs to be verified after you publish it.

## 9. Prepare the interview demo

- Read `LEARNING_GUIDE.md` and explain the loop without looking at code.
- Run one real-provider investigation, download its trace, and keep it alongside your demo plan. One live Gemini comparison has passed, but real-provider root-cause performance has not been measured by the checked-in mock benchmark.
- Open your free-host URL a minute before a demo, allowing the service to wake.
- Explain one failed query and the agent's recovery, one rejected/withheld claim, and one limitation.
- Put the repository URL and live demo URL on your resume. Describe what you built; only claim evaluation improvements your measured results support.
