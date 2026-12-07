# Learn Lens in one day

## Morning: data and calculations

Start with `app/data.py`: a CSV is loaded into DuckDB and profiled. Shape/type heuristics suggest columns, but the UI allows explicit choices. Content fingerprints identify changed data. Read `app/analytics.py`: column selection, the typed operation schema, controlled SQL, then `computed_claims`. Every number in a claim comes directly from a successful result.

Understand the composition example: compute the mean for each product category across all orders. For each region, weight those pooled category means by that region's observed order mix. Compare this expected regional gap with the observed gap. The remaining difference is descriptive; neither part establishes causation. Missing group/control/non-finite measure rows are excluded and counted.

## Midday: the two AI roles

Read `app/bounded_workflow.py`. First calculate a baseline. The investigator receives the question, column metadata and actual aggregate results, then chooses finish, another group comparison, composition, or correlation. It gets one follow-up, which can screen up to five plausible factors, rather than an unbounded tool loop. Broad association questions must check factors beyond an incidental baseline ranking. Code calculates and formats findings. In `app/answering.py`, the investigator writes a short answer to the exact question, citing computed finding IDs. Unknown citations and unsupported numbers are discarded. The critic in `app/critic.py` receives only the claims and cited evidence, through a separate prompt/request. The same model may fill both roles; it is not an independent source of truth.

A valid JSON schema constrains the action shape; it cannot prove that a choice or interpretation is sensible. Validate columns and cite actual results. Critic accept/reject/needs-more-evidence labels remain visible. The critic checks answer sentences too; only accepted AI sentences are displayed. Raw measurements are retained for inspection even when a critic flags an interpretation. No critic feedback triggers another model loop.

## Afternoon: reliability and the web app

Read the short provider cooldown and result-cache modules. Understand normal three-request behavior, the shared four-attempt ceiling, timeout, local fallback, and cache invalidation. Local fallback performs actual measurements, and is explicitly labelled. It does not simulate successful AI reasoning.

Follow `app/main.py`: upload -> start -> background analysis -> SSE events -> SQLite history -> report/trace export. One active investigation keeps resource use bounded. In `frontend/app.js`, follow the start handler, streaming parser, event handler and report rendering. Untrusted text is escaped. Reconnection resumes after the last received event.

SQL runs on authorized Parquet snapshots in a child process with output/memory/time limits. Restricted Python is an existing developer tool; the bounded public workflow uses fixed analytical operations and does not ask models to generate code. The FastAPI service serves the frontend too, so one Render deployment is enough.

## Evening: demonstrate and defend

Run the tests and offline reliability evaluation from `MANUAL_STEPS.md`, then one live sample. Explain the exact computation, show a step citation, switch AI off, and repeat a reviewed request to demonstrate cache reuse.

A concise interview explanation:

> I built a bounded data-investigation agent with separate investigator and critic roles. The investigator chooses one analytical follow-up using actual results. Validated code computes the numbers and generates cited findings. An independent prompt reviews them. Request budgets, caching and an explicitly labelled local fallback make the demo usable under free API quotas.

Be candid about tradeoffs: the workflow covers descriptive group comparisons, correlations and composition checks. It does not answer arbitrary questions, infer causality, or guarantee hosting uptime. A critic can miss mistakes. The tests measure specific arithmetic and failure behavior; one successful live run is not a general reasoning benchmark.

## Release audit lessons

Read `app/question_scope.py`: a request for a total is different from a mean, and unsupported forecasts/date filters are declined before any model call. Boolean outcomes are represented as true-outcome percentages; differences use percentage points. An unmatched outcome asks the user to choose a measure.

For teacher/subject comparisons, check shared control levels. If each compared teacher is the sole contributor to a different subject mean, the pooled benchmark reproduces the gap by construction. A zero arithmetic residual is not a complete explanation. Numeric facts, overlap warnings and independent Python checks therefore matter even when the critic says accept.

Factor screening includes numeric and categorical candidates. Ordered outcome bands are flagged as possible label leakage; that heuristic is not proof that a field was derived from the outcome. Pairwise correlations and categorical mean gaps cannot be ranked as a single adjusted predictor-importance measure.

The [release audit](eval/results/release-audit/results.md) shows actual questions, fixes, reference calculations and live usage. In an interview, explain these boundaries directly. The Docker dependency lock makes the verified Linux build reproducible; your laptop is not part of the hosted request path.
