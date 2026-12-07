# Verification - bounded-v2

Date: 2026-12-07. These checks concern the simplified active workflow. Earlier checks are archived in [verification-legacy.md](verification-legacy.md).

## Automated checks

- Full offline suite: **141 tests passed**, with one installed Starlette/httpx deprecation warning. Command: `.\venv\Scripts\python.exe -m pytest -q --disable-warnings`. Tests use real DuckDB calculations with injected provider behavior; no live requests.
- Coverage includes temporary/daily quota errors, missing provider configuration, timeouts, invalid JSON and bounded repair, shared three-attempt ceiling, critic failure/rejection, independent critic context, cache reuse/corruption/content invalidation, exact numeric expectations, non-finite values, constant correlation, text-only data, quoted column names, five bundled schemas, upload limits, concurrent-run rejection, sample reuse and SSE resume. Existing SQL/Python isolation and resource-limit tests remain.
- Offline reliability evaluation: **10/10 checks passed**, across five schemas in local mode and with injected daily quota exhaustion. Means match independent Python CSV/statistics calculations. It consumed zero real API calls. [Saved results](../eval/results/bounded-reliability/results.md).
- JavaScript syntax check passed. Headless Chromium at desktop and 390-pixel mobile widths passed local report completion, main-report measurement tables, column controls, actual saved Groq-review rendering, step citations, history, HTML escaping and no horizontal overflow. No JavaScript exceptions. The saved Groq trace was replayed for the reviewed-report rendering check; that browser check itself did not make live model calls.
- Linux Docker image built and passed `scripts/check_deployment.py` under `--memory=512m --cpus=1 --network=none`. Real HTTP/SSE, history, version-2 trace export, three computed findings, zero tool errors, non-root runtime, no `.env` in image, and restricted Python all passed.
- Credential scan found no configured provider keys in source, documentation or saved evaluation evidence. `.env`, virtual environments and runtime data remain ignored.

## Actual provider integration

One fresh Groq `openai/gpt-oss-20b` run on the 600-row ecommerce question completed in **6.48 seconds** using **two successful requests**, **2,229 input + 421 output tokens**, two controlled analyses, zero tool errors and three critic-accepted findings. The investigator selected the product-category composition check after seeing the baseline. Independent Python tests check the regional means and composition benchmark numerically.

The same unchanged request then completed from cache in **1.08 seconds**, with **zero API attempts and zero recomputed tools**. Replayed evidence is marked cached. See [the live record](../eval/results/bounded-live/results.md), [fresh summary](../eval/results/bounded-live/summary.json), and [cached summary](../eval/results/bounded-cache/summary.json).

## Practical limits

These checks demonstrate the supported descriptive workflow and recovery from specified failures. They do not prove arbitrary-question accuracy, causal discovery, unbounded concurrency, unlimited free API use or uninterrupted hosting. Free-tier quotas remain enforceable. Provider unavailability returns clearly labelled local results; an unavailable server/network still requires recovery. Free-host cache/history/uploads are ephemeral.

No cloud resources were published, and account billing tiers were not inspected. Restart your old local server and hard-refresh the page. Setup and cloud publication steps are in [MANUAL_STEPS.md](../MANUAL_STEPS.md). Ollama has not been added.
