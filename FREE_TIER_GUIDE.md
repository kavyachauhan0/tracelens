# Free API behavior

The displayed answer comes from controlled calculations and a deterministic natural-language renderer. Model calls add analysis selection and advisory review; they do not write numerical answers.

| Request type | Normal API calls |
|---|---:|
| AI disabled, missing key or provider cooling down | 0 |
| Unsupported question or unmatched outcome | 0 |
| Simple summary/ranking | 1 critic request |
| Explanatory question needing a follow-up | 1 investigator + 1 critic request |
| Cached completed review | 0 |

Three attempts is the shared hard ceiling, including one JSON repair when needed. Provider requests have a maximum 12-second timeout by default. Quota errors do not trigger an automatic retry storm, provider/key rotation or a paid upgrade. Code cannot increase your account's actual quota.

A process-local cooldown follows failures: normally 30-120 seconds for transient failures and one hour after detected daily quota exhaustion. This is a conservative policy, not a promise about the provider reset time. Calculations remain available in that period. The investigator and critic may use the same model with separate prompts and contexts; they still share that provider's quota.

Completed reviews are cached for 24 hours with a 50-entry cap. Keys include data content, question, selections, provider/model and workflow version. Changed content invalidates reuse. Failed-AI reports are not cached as successful reviews. Free ephemeral hosting may lose the cache/history/uploads on restart.

A historical nine-question integration run used 11 live Groq calls and 15,840 provider-reported input/output tokens. Eight supported answers were identical with and without AI; the ninth request was declined as an unsupported forecast with zero calls. Live calls were deliberately paced; this total is not a guaranteed cost or rate for other data/questions. See [the recorded integration](eval/results/provider-integration.json).

To test without spending quota, uncheck Enable AI investigator and critic, run the regression suite, or run `python -m eval.screenshot_review` using the project virtual environment. The `--live` flag explicitly opts in to actual model requests.

Public visitors and other applications share your account limits. If the quota runs out, AI review/selection may be unavailable while supported local answers continue. No laptop-hosted Ollama fallback is needed; it would not run while your laptop is off.

Render Free can sleep after idle periods and loses local filesystem changes on restarts/spin-downs. A sleeping or suspended server cannot serve calculations until it is available again. Check [Render's free service limits](https://render.com/docs/free) and [your Groq limits](https://console.groq.com/docs/rate-limits) before publication. A free-plan demo is possible within its allowances; code does not guarantee zero account charges under every billing configuration.

Follow [MANUAL_STEPS.md](MANUAL_STEPS.md) for current settings and publication steps.
