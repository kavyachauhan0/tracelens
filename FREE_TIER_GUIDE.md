# Running TraceLens on free API quotas

You do not need to upgrade billing to handle a temporary per-minute token limit. The app now makes smaller requests, waits for the provider reset, shows the wait in the UI, and continues the same investigation. This does not create unlimited free capacity: daily limits still apply.

## What changed

- Prompts omit repeated metadata and duplicate copies of completed queries. SQL result rows are sent as arrays with one shared column list; every analytical row and value is preserved. Full original profiles and results remain in the trace.
- The model produces a short report draft containing claims and limitations. Python derives the display fields; the model no longer repeats the report, findings, query history and evidence in multiple fields.
- The critic receives each cited evidence step once, even if several claims cite it. Its context remains separate from the investigator's.
- Groq output is capped at 2,048 tokens and GPT-OSS uses low reasoning effort. These are resource/latency choices, not claims of improved reasoning accuracy.
- Temporary 429 responses use Retry-After, token-reset headers and duration hints such as 735ms. A repeated limit gets a longer reset wait, capped at 75 seconds per retry. The UI and trace show cooldown/resume events. The SSE connection sends heartbeats during waits.
- Six planning actions and four analytical tool calls are the default. A tool limit still allows a final decision; further tools are blocked. Accepted partial findings survive budget exhaustion. The shared 16-attempt limit covers both agents and retries, and two calls are reserved for report/critic work.
- The overall timeout is six minutes, including waits. Daily quota exhaustion and requests that are individually too large are not retried as though time alone could fix them.

## What to do now

The repair preserved your selected Groq key/model and adjusted the old investigation budgets/timeout where the previous recommended defaults were present. Restart the server to reload cached settings:

```powershell
Set-Location 'C:\data investigation agent'
# Stop your running Uvicorn process with Ctrl+C first.
Remove-Item Env:LLM_PROVIDER -ErrorAction SilentlyContinue
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Refresh the browser with Ctrl+F5 and start a new investigation. Old failed history entries do not change. If a cooldown appears, let that investigation continue; starting another run does not refill the allowance.

For reference, the free-tier configuration is:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=YOUR_EXISTING_FREE_GROQ_KEY
GROQ_MODEL=openai/gpt-oss-20b
CRITIC_ENABLED=true
CRITIC_PROVIDER=groq
CRITIC_MODEL=
GROQ_FALLBACK_ENABLED=false
GROQ_MAX_COMPLETION_TOKENS=2048
GROQ_REASONING_EFFORT=low
MAX_ITERATIONS=6
MAX_TOOL_CALLS=4
MAX_TOOL_ERRORS=3
MAX_LLM_CALLS=16
MAX_CRITIC_ROUNDS=1
INVESTIGATION_TIMEOUT_SECONDS=360
LLM_MAX_RETRIES=4
LLM_REQUEST_TIMEOUT_SECONDS=35
LLM_RETRY_MIN_WAIT_SECONDS=1
LLM_RETRY_MAX_WAIT_SECONDS=20
LLM_RATE_LIMIT_MAX_WAIT_SECONDS=75
APP_ACCESS_TOKEN=
ALLOWED_ORIGINS=[]
```

Keep your real key instead of the placeholder, and keep your own supported model if you deliberately chose a different one. Never commit `.env`. If you already deployed, push the code changes and use the same non-secret settings plus your private key in Render's Environment settings. Your laptop still does not need to remain on after deployment.

## Test without wasting API allowance

- Run the offline tests and mock UI for ordinary code changes. They use real DuckDB/Python computations with mocked model decisions and do not establish AI reasoning accuracy.
- Test one real question using the UI. A direct question such as “Which region has the highest average total_amount? Report means and sample sizes only” is a good integration check before an explanatory question.
- Optional: run one saved live check instead of the entire ablation:

```powershell
.\venv\Scripts\python.exe -m scripts.check_live --allow-network --question "Which region has the highest average total_amount? Report means and sample sizes only." --output .test_runs/my-live-check
```

The script explicitly opts into provider quota and saves actual results. Its strict success exit code requires a finished report with claims; a budget-limited partial result is saved with a nonzero exit code and must not be presented as a fully answered question.

Do not run the full 12-investigation real-provider ablation after every edit. Inspect the per-run `input_tokens`, `output_tokens`, request counts and cooldown metrics first. Reported token counts come from successful Groq responses; failed-request usage can be unknown. All visitors to your public demo share the server's provider allowance.

## Actual live checks

On 2026-12-07, a real free Groq run of the descriptive question finished in **54.78 seconds**, including a **45-second cooldown**, with one SQL query and five critic-accepted findings. The more complex order-mix question returned three accepted partial findings in **148.64 seconds** and withheld unsupported explanations. It did not establish that order mix caused the regional difference.

These are individual integration checks, not a general accuracy guarantee or a critic ablation. The actual summaries, queries, token counts and critic verdicts are in [eval/results/groq-free-tier/results.md](eval/results/groq-free-tier/results.md).

Current provider references: [Groq rate limits](https://console.groq.com/docs/rate-limits) and [GPT-OSS reasoning settings](https://console.groq.com/docs/reasoning). Exact account limits may differ. No paid upgrade, limit bypass, or new key is required for the cooldown mechanism.
