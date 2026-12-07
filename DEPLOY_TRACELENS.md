# TraceLens: local setup to a public deployment

Deploy the whole app as one Render free web service. Render runs its own copy of the code and Docker image, so your laptop can be switched off afterward. You do not need to run Docker Desktop, Uvicorn, VS Code, a tunnel, or a separate frontend on your laptop to keep the deployed app available.

Local checks include offline tests, live Gemini/Groq investigations and a Docker smoke check under 512 MB RAM / one CPU. For free Groq use, follow [FREE_TIER_GUIDE.md](FREE_TIER_GUIDE.md), including the six-minute timeout that accommodates visible per-minute cooldowns. The actual Render URL still needs the final check after you deploy it.

## 1. Install dependencies locally

Open PowerShell:

```powershell
Set-Location 'C:\data investigation agent'
if (-not (Test-Path .\venv\Scripts\python.exe)) { python -m venv venv }
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

## 2. Check your real AI configuration

Keep your key only in `.env` locally, and later in Render's environment settings. The current Gemini integration has been live-tested. Set these values in `.env`:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=YOUR_NEW_GEMINI_KEY
GEMINI_MODEL=gemini-3-flash-preview
CRITIC_ENABLED=true
GROQ_FALLBACK_ENABLED=false
```

Replace the placeholder with your actual free-tier key from <https://aistudio.google.com/apikey>. If you have already replaced the old exposed key and configured these values, keep your existing configuration. Do not paste the key into a tracked file, GitHub, frontend settings, or chat. Revoke any credentials that were in the original `.env.example`; the current template contains placeholders.

Keep `CRITIC_PROVIDER` and `CRITIC_MODEL` empty to reuse Gemini with a separate critic prompt. You do not need a Groq key for this path. Use the free API quota; do not enable a paid plan for this demo.

### Alternative after the observed Gemini daily limit: Groq for both agents

The configured Gemini project reported only 20 free requests per day during the follow-up test. For development and a shared demo, Groq is a practical alternative already supported by the code. Its published limits for `openai/gpt-oss-20b`, checked on 2026-12-06, list 30 requests/minute, 1,000 requests/day, 8,000 tokens/minute and 200,000 tokens/day. These are not 1,000 investigations: each investigation makes several calls and consumes tokens. Exact account limits can differ; check [Groq rate limits](https://console.groq.com/docs/rate-limits) and your account's Limits page.

Generate a new key in your free Groq account at <https://console.groq.com/keys>. To switch both roles, use:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=YOUR_NEW_FREE_TIER_GROQ_KEY
GROQ_MODEL=openai/gpt-oss-20b
CRITIC_ENABLED=true
CRITIC_PROVIDER=groq
CRITIC_MODEL=openai/gpt-oss-20b
GROQ_FALLBACK_ENABLED=false
```

Restart the local server using step 3. For cloud hosting, use these values in Render's Environment settings instead of the Gemini values in step 6, then save/redeploy. The two agents still have separate responsibilities and prompts. This recommendation concerns quota availability; a successful live Groq investigation and token-limit behavior still need verification before claiming the Groq configuration is deployment-tested. The relatively tight per-minute token limit can be reached with long tool-result histories. Do not enable paid billing to bypass limits.

## 3. Try it locally once

Remove any previous terminal override so `.env` is respected:

```powershell
Remove-Item Env:LLM_PROVIDER -ErrorAction SilentlyContinue
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open <http://localhost:8000>. The badge should show Gemini rather than Offline demo. Choose **Ecommerce**, then **Start investigation**. Check the report, click a step citation, and download a trace. Press Ctrl+C afterward. Local Docker is not required for this step.

Tests and evaluations have already been run; rerunning a full real-model benchmark is not required to deploy. Optional offline checks are in `MANUAL_STEPS.md`.

## 4. Push the repository to GitHub

On GitHub, create an empty repository named `tracelens`. Public is suitable if you want interviewers to inspect the code. Do not initialize it with another README or license; those files already exist locally.

Check that your private environment file is not tracked:

```powershell
git status --short
git ls-files .env
```

`git ls-files .env` must print nothing. The implementation already has local commits. With the GitHub repository created, replace YOUR_USERNAME below:

```powershell
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/tracelens.git
git push -u origin main
```

There was no remote configured when these instructions were written. If you already added one afterward, inspect `git remote -v` and use your intended remote rather than adding `origin` again. Authenticate to GitHub when prompted by Git Credential Manager.

## 5. Create the Render deployment

1. Sign in to <https://render.com> and connect the GitHub account containing the repository.
2. Select **New → Blueprint** and choose `tracelens`.
3. Select branch `main`; use the root `render.yaml` file.
4. Confirm the web service uses the **Free** plan. Do not add a database, persistent disk, worker or paid service.
5. Deploy the Blueprint. Render builds the Dockerfile remotely and starts the service. No local Docker process is involved.
6. Wait for the service to become **Live**. Copy the actual `https://…onrender.com` URL shown on its page.

The checked-in Blueprint deliberately starts with `LLM_PROVIDER=mock`. Complete step 6 to enable real AI instead of the scripted demo.

Reference: [Render Blueprints](https://render.com/docs/infrastructure-as-code).

## 6. Configure Gemini on Render

In the Render service, open **Environment** and set:

| Name | Value |
|---|---|
| `LLM_PROVIDER` | `gemini` — change the Blueprint's default `mock` value |
| `GEMINI_API_KEY` | Your actual new free-tier key |
| `GEMINI_MODEL` | `gemini-3-flash-preview` |
| `CRITIC_ENABLED` | `true` |
| `GROQ_FALLBACK_ENABLED` | `false` |

Keep `APP_ACCESS_TOKEN` empty, as configured in the Blueprint, so the public demo opens without a password. If you already deployed an earlier version that generated a token, clear its value in Render and save/redeploy. Save and deploy the environment changes. Your local `.env` is not uploaded into the image, so the cloud key must be entered here separately.

Reference: [Render environment variables](https://render.com/docs/configure-environment-variables).

## 7. Open and share the public app

1. Open the Render URL.
2. In the app, select **Settings**. Leave **Backend URL** empty because the frontend and backend run together.
3. No access password is required. The optional password field stays hidden when the backend does not require one.
4. Confirm that the badge shows Gemini. Run one sample, open its citations and download the trace.
5. Send the URL to a friend or interviewer. Test from another laptop or phone, then switch your own laptop off and open the URL again.

Visitors only need a browser and the URL. They do not need Python, Docker, your API key, your local files, or their own provider account.

The default deployment is a fully open demo: `APP_ACCESS_TOKEN` is empty and no login or password is required. Investigations use the provider configured on the server.

## 8. Know the free-host limits

- After 15 idle minutes, the free Render service sleeps. Opening the URL wakes it up, usually taking about a minute. This happens independently of your laptop.
- Uploads, local databases, history and traces are temporary and can disappear when Render restarts, redeploys or spins down. Download reports you want to keep.
- Free hosting and model API quotas are limited. Stay on the free plan and review account usage; do not add paid upgrades.
- To avoid Render overage charges, use the Free service without adding a payment method. Render documents that bandwidth overages can be billed when a payment method is present; without one, services/builds are suspended at the applicable limits instead. Use the supplied `onrender.com` URL rather than purchasing a domain.
- In Google AI Studio, confirm the API key belongs to a **Free Tier project with billing disabled**. A successful API request does not establish the project's billing tier. Gemini 3 Flash Preview currently lists free-tier input/output as free of charge, but paid-tier keys are billed under paid-tier pricing. The app's per-investigation call budget is not an account spending cap. Account billing settings were not inspected by the local integration check.
- The application supports one investigation at a time and shared history. Use sample or synthetic data for the public portfolio demonstration.

Reference: [Render free-service limits](https://render.com/docs/free).

API cost references: [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3-flash-preview) and [Gemini billing tiers](https://ai.google.dev/gemini-api/docs/billing).

## Later code updates

Make and verify your change locally, then commit and push it:

```powershell
git add PATHS_YOU_CHANGED
git commit -m "Describe your change"
git push
```

With automatic deployments enabled for the connected branch, Render rebuilds the hosted app after a push. It uses the GitHub copy of the code; your laptop does not have to stay online after the push.

## If a sample returns no findings

The earlier action-budget path discarded successful analyses when the model did not choose `final`. This has been fixed: the planner sees its remaining budget, and reserved calls generate a reviewed partial report at an analysis limit. Refresh the page and start a new investigation; old history entries do not change. If your local Uvicorn process was not started with `--reload`, stop it with Ctrl+C and run the startup command in step 3 again. No increase to MAX_ITERATIONS is required for this fix.

The follow-up Gemini retest also encountered the project's free daily quota of 20 requests. This is the limit reported by that project during the test, not a universal quota guarantee for all users/models. Once a daily quota is exhausted, wait for the provider's reset or deliberately configure another free provider; repeating the same request cannot restore the daily allowance. Daily-quota errors now show a short message and are not retried. The current critic-enabled flow makes multiple provider calls per investigation, so a small daily quota supports only a few investigations. No paid billing upgrade is required to wait for the free reset.
