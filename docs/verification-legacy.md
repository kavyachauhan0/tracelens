# Historical verification - previous open-ended workflow

# Verification record

Date: 2026-12-06. The initial repair used offline checks. A subsequent live Gemini check used provider quota; no external hosting resources were created or published.

## Completed checks

- `python -m pytest -q -p no:cacheprovider --basetemp .test_runs/<fresh-directory>`: **112 passed** on the final recheck (the previous 111-test suite also passed before the Gemini regression was added). One installed Starlette/httpx integration deprecation warning remains; no test failures. Tests use injected or mock providers and real DuckDB data.
- `node --check frontend/app.js`: passed.
- `python -m eval.ablation --provider mock --repeats 2`: **24 completed investigations**, six generated cases under each critic setting with two repeats. The actual CSVs, metrics and JSON traces are saved in `eval/results/mock/`.
- Headless Chromium at 1440-pixel desktop and 390-pixel mobile widths: sample loading, investigation completion, two findings, citation navigation to actual tables, history dialog on mobile, and HTML escaping passed. No browser JavaScript exceptions and no mobile horizontal overflow. Screenshots are in `docs/screenshots/`.
- API tests cover actual CSV upload, investigation, SSE completion, SQLite history, trace download, replay after removing in-memory events, deletion, upload limits, shared-password access and concurrent-run rejection.
- Tool tests exercise SQL writes/file-access rejection, table scope and joins, timeouts, row/output limits, non-finite values, safe Python calculations, rejected imports/object access/mutation, collection allocation bounds and persisted dataset metadata.
- Agent tests exercise full evidence in context, SQL-error recovery, hypothesis revisions, trace shape, citation rejection, step/call budgets, missing critic verdicts, accept/reject/needs-more-evidence, bounded follow-up, disabled critic, and numeric-only CSVs.
- Source scan found no provider-key patterns outside the intentionally ignored local `.env`. `.env.example` has placeholders. Docker copies only the runtime source/assets and excludes `.env`, the virtual environment and local data.

## Actual ablation interpretation

Planted-factor recovery was **33.3% with critic OFF and ON**. Each setting had 12 runs, zero between-repeat variance, zero tool errors and zero causal claims. Average provider-method attempts were 6 OFF and 7 ON; these were mock method calls, not network requests. No accuracy gain is demonstrated. The false-causal-claim metric is trivially zero when the agent makes no causal claims. The full metric definitions and limitations accompany the generated table.

## Remaining manual verification

- Full real-model quality ablations and Groq integration. One live Gemini integration task now passed, as documented below. Replace the keys from the original example before publishing.
- Verification on the actual hosting service. The Docker build and local Linux container check now pass, as documented below.
- Render deployment and optional Vercel static hosting. No external repository was created or pushed, and nothing was published. Free-plan quotas, cold starts and ephemeral storage apply.

All user actions, including those remaining checks, are in [MANUAL_STEPS.md](../MANUAL_STEPS.md). The restricted Python subset and single-service deployment are intentional scope choices. Citation validation does not prove numerical entailment or causal identification; the critic remains fallible. Treat this as a transparent portfolio demonstration, not a production multi-tenant analytics service.

## Follow-up deployment and live-provider checks

The user requested a new readiness check. The local 111-test suite passed again, but a real Gemini request exposed an SDK issue that mock tests did not catch: `response_schema` rejected the next-action union's `oneOf`. Fixed the adapter to use the SDK's JSON Schema field, preserved tool-parameter dictionaries, and added an offline regression using the actual SDK config parser. The supported Google SDK range is now `>=2.25,<4`; the live check used 2.25.0 and the Linux image built with 3.7.0.

The corrected live investigation finished in 36.29 seconds using seven Gemini method calls, one successful SQL query, zero tool errors and one critic-accepted cited claim. Its calculated regional means were exactly 100.5 and 50.5, with n=3 each. Sanitized before/after summaries and traces are in [the live smoke results](../eval/results/live-smoke/results.md). This is a single descriptive integration task, not a measured general reasoning accuracy or real-provider critic ablation.

`docker build -t lens:verification .` passed. The image then passed `scripts/check_deployment.py` via stdin under `--memory=512m --cpus=1 --network=none`: real HTTP and SSE, two report findings, history, trace export and restricted Python computation all passed with zero tool errors. The check confirmed a non-root runtime and absence of `.env` from the image. Linux SQL and Python workers were exercised under their configured process/resource limits. This does not replace checking the eventual Render deployment.

## Empty-report follow-up

The user's ecommerce investigation exposed a separate real-world gap: eight tool calls (seven successful, one unsupported Python loop) consumed the action limit before the model chose final. The old budget path skipped report/critic generation and discarded all candidate findings. The loop now supplies remaining budgets to the planner, reserves provider calls for reporting/review, and stops tools before producing an explicitly inconclusive partial report from accepted evidence. Pending/rejected claims remain withheld. Existing accepted claims also survive interrupted follow-ups. The restricted Python contract/error is more explicit, and the UI shows Partial findings when an incomplete investigation has accepted claims.

Targeted agent/budget tests passed, and a real browser check of a one-step mock run produced one cited partial finding with no JavaScript errors or mobile overflow. A fresh real Gemini retest of the exact ecommerce question ran two successful SQL queries, then the provider reported its project's 20-request free daily allowance was exhausted. Live report verification is therefore incomplete; the failed retest is preserved, and no further live requests were made. Daily-quota errors are now concise and non-retryable. See [the regression evidence](../eval/results/budget-regression/results.md).

Final budget/quota regression suite: **121 tests passed** in 58.93 seconds, with one dependency deprecation warning. `node --check frontend/app.js` passed. The one-step browser regression produced one cited partial finding and passed mobile layout/history and escaping checks.


## Free Groq token-window recovery ? 2026-12-07

The user screenshot showed a temporary token-per-minute rejection before the first tool: limit 8,000, used 3,411, requested 4,687. The old client treated it as an ordinary short-backoff exception and displayed a raw provider error. The request path now compacts redundant schemas/profiles/history, keeps all analytical values in row arrays, limits Groq output, uses low GPT-OSS reasoning effort, respects reset timing, and streams explicit cooldown/resume events. Daily/oversized limits stay distinct. SSE heartbeats cover long waits. Smaller defaults (6 actions / 4 tools / 16 shared attempts / 360 seconds) preserve capacity for review.

The final offline suite passed **137 tests** in **116.94 seconds**, with one installed dependency deprecation warning; JavaScript syntax passed. The tests cover millisecond/second/minute duration parsing, server reset hints, bounded repeated cooldowns, non-retryable oversized requests, final retry messaging, exact evidence round-tripping, schema compaction, output caps, and API streaming/history/trace delivery of waits/resumes. Browser checks passed cooldown/resume rendering, normal reports, mobile layout/history and escaping with no JavaScript exceptions. The cooldown screenshot uses an injected offline event, not another live API run.

Three actual Groq runs are saved in [the free-tier checks](../eval/results/groq-free-tier/results.md): an older long-budget partial run, the focused order-mix partial run, and a descriptive comparison that finished normally. The focused run retained three critic-accepted findings in 148.64 seconds; the descriptive run completed in 54.78 seconds with five accepted findings. Temporary limits were recovered, not replaced by mock answers. Unsupported causal/explanatory claims were rejected or withheld. These checks do not establish general accuracy or critic effectiveness.

The local .env update changed only previous default budget/timeout values, preserving selected providers/models and keys. No new key, paid plan, hosting resource or external deployment was created. Current manual steps and repeatable one-question checks are in [FREE_TIER_GUIDE.md](../FREE_TIER_GUIDE.md).
