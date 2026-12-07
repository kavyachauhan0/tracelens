# TraceLens: local setup, GitHub and deployment

## 1. Run your existing checkout

The existing `venv` and `.env` were kept. Old generated investigations, uploads and caches were reset during cleanup. No additional packages are required for the rename.

```powershell
Set-Location 'C:\data investigation agent'
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://localhost:8000 and press Ctrl+F5. Leave Backend URL empty in Settings when the API and frontend run together. Run a new question. See [DEPLOYMENT_CHECKS.md](DEPLOYMENT_CHECKS.md) for five samples and expected results.

For a fresh clone, follow README.md to create `.venv` and install requirements. The commands below use the existing checkout's `venv`; use `.venv` instead if that is the environment you created.

## 2. Environment settings

Your real `.env` stays local and ignored. Keep your own key/model. Example values:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=YOUR_OWN_KEY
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

A blank critic provider/model reuses the investigator model with a separate prompt. No public password is required. `GROQ_FALLBACK_ENABLED=false` disables an older automatic provider-switching option; it does not disable Groq as the primary provider. `LLM_PROVIDER=mock` computes real results without model calls.

Terminal environment variables override `.env`. If you previously set a provider override, remove it before restarting:

```powershell
Remove-Item Env:LLM_PROVIDER -ErrorAction SilentlyContinue
```

That removes only this terminal's override; it does not delete a key or change the `.env` file.

## 3. Verification

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m eval.screenshot_review
```

The default checks use no provider quota. Generated evaluation reports and traces are under `data/evaluations/` and are ignored by Git. A small checked snapshot remains in `eval/results/`.

Optional real integration check, which consumes your configured API quota:

```powershell
.\venv\Scripts\python.exe -m scripts.check_live --allow-network
```

## 4. Upload to your repository

Follow [GITHUB_UPLOAD.md](GITHUB_UPLOAD.md). The local remote is configured for https://github.com/kavyachauhan0/tracelens. Your manual publication command is `git push -u origin main`. No push was performed as part of the local cleanup.

## 5. Deploy the complete app

1. Sign in to https://render.com and connect your GitHub account/repository.
2. Choose New > Blueprint and select `kavyachauhan0/tracelens`, branch `main`, using root `render.yaml`.
3. Confirm that the `tracelens` web service uses the Free plan. It needs no additional managed database, worker or paid disk.
4. Deploy. Render builds the Docker image remotely with `requirements-linux.lock`. Local Docker can be off.
5. In the service's Environment settings, change `LLM_PROVIDER=mock` to `groq`, enter your `GROQ_API_KEY` privately, and set `GROQ_MODEL` to your chosen model. Keep `CRITIC_ENABLED=true`; blank critic provider/model means the same model through a separate prompt. Keep `APP_ACCESS_TOKEN` blank for your open demo.
6. Save/redeploy and open the service's HTTPS URL. Leave Backend URL empty in the UI.
7. Test the five sample questions from another device. Turn your laptop off and check the public URL again.

Your local `.env` is not part of the image; cloud keys must be entered separately. With no key, hosted local calculations still work. Render's free web services can sleep after idle periods and lose local uploads, SQLite/DuckDB files, traces and cache when restarted or spun down. Download reports you want to keep. A shared demo has no private user accounts/history isolation; use synthetic data. Free plans and API quotas are bounded, and account billing settings still matter.

This deployment does not require your laptop to remain on. It does not guarantee uninterrupted free-host uptime. Sources: [Render free services](https://render.com/docs/free), [Groq rate limits](https://console.groq.com/docs/rate-limits).

## 6. Optional separate Vercel frontend

The Render URL already serves everything. If you want a separate Vercel URL:

1. Set `apiBase` in `frontend/config.js` to your real Render HTTPS URL, commit and push.
2. Import the repository in Vercel with Root Directory `frontend`, framework Other, no build command, and the existing `vercel.json`.
3. Set Render's `ALLOWED_ORIGINS` to the exact Vercel origin, for example `["https://your-tracelens.vercel.app"]`, then redeploy.
4. Test the Vercel page. Keys belong only on Render; Vercel hosts this static UI, not the analytical backend.

## 7. Private revision guide

Open `.local/TraceLens_Interview_Prep.html` directly in your browser. It follows the attached guide's study-friendly layout, with search, expandable questions, theme switching, print support and a revision checklist. It works offline and is excluded from Git and Docker.

## Cleanup note

Obsolete tracked files and generated investigations/uploads/cache were removed. Six older Windows-protected fixture folders remain under ignored `.test_runs/`: all1, all2, api1, evidence1, final1 and tools1. They are not Git-tracked or part of Docker. If you want to remove them from disk, close any test processes and delete `.test_runs` using the Windows account that owns those files. This is optional for uploading or deployment.
