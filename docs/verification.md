# Verification record

Date: 2026-12-06. No real-provider API quota or paid services were used.

## Completed checks

- `python -m pytest -q -p no:cacheprovider --basetemp .test_runs/final2`: **111 passed** in 34.95 seconds. One installed Starlette/httpx integration deprecation warning remains; no test failures. Tests use injected or mock providers and real DuckDB data.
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

- Real Groq/Gemini investigations and real-model ablations. Existing keys from the original example should be replaced first. Model availability, free quotas and end-to-end provider behavior were not verified with a live API.
- Docker image build and Linux worker resource limits in the actual hosting environment. No usable Docker CLI/daemon was available in this session.
- Render deployment and optional Vercel static hosting. No external repository was created or pushed, and nothing was published. Free-plan quotas, cold starts and ephemeral storage apply.

All user actions, including those remaining checks, are in [MANUAL_STEPS.md](../MANUAL_STEPS.md). The restricted Python subset and single-service deployment are intentional scope choices. Citation validation does not prove numerical entailment or causal identification; the critic remains fallible. Treat this as a transparent portfolio demonstration, not a production multi-tenant analytics service.
