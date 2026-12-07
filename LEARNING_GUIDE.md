# Understand and defend Lens in one day

Lens is a bounded data-investigation demo: CSV + question -> controlled calculations -> a readable cited answer, with optional investigator and critic roles. You should be able to explain every step without claiming it is a general data scientist.

## Morning: follow the numbers

Start with an Ecommerce sample and ask: What is the total total_amount by region? Which region contributes the most? Read the direct answer and follow its evidence citation. North contributes 106,188.36 out of 334,011.09, about 31.792%. Open the calculations and inspect the total column; the chart uses the requested statistic rather than always showing means.

Read `app/data.py`, then `app/question_scope.py` and `app/analytics.py`. Understand ingestion, numeric/boolean types, column matching, requested statistic and the controlled SQL operations. Explicit UI choices override automatic matching. All rows in the primary CSV are used; arbitrary row/date filters are not applied.

Read `app/answering.py`. First check count/mean/total identities, ranges and gap arithmetic. Then choose a small renderer based on the operation. These renderers produce actual natural-language answers from typed results, not a dump of generic statistics. Each sentence links to calculated findings and tool steps. No model writes or approves the displayed numbers.

## Midday: the two AI roles

Read `app/bounded_workflow.py`. The baseline is calculated first. For an explanatory question, the investigator sees column metadata, the question and compact baseline results, then selects one typed follow-up. Available choices are another group comparison, factor screening, composition or correlation. It cannot emit executable SQL/Python. Explicit controls and requested named factors are respected. A local policy provides the bounded follow-up when AI is unavailable.

The critic in `app/critic.py` receives only the proposed findings/answer and cited observations through a separate prompt. It does not see the investigator conversation. The same model can fill both roles; a separate prompt does not make it an independent source of truth. Its feedback is advisory. A wrong rejection once hid the correct regional ranking: that failure is now a regression test, and review feedback cannot delete or alter a calculated answer.

Simple questions skip the investigator: one critic call is enough. Explanatory questions normally use two model calls total. The shared cap of three includes JSON repair. Neither role starts another open-ended reasoning loop.

## Afternoon: reliability and the web app

Read `app/provider_health.py` and `app/result_cache.py`: failures cause cooldowns, completed reviews use a versioned content-keyed cache, and cached repeats use no calls. Missing keys, rate limits, invalid JSON and timeouts retain local calculations with a clear review-status note. This does not create extra provider quota or keep a stopped server available.

Follow `app/main.py`: upload -> start -> background analysis -> SSE events -> SQLite history -> report/trace export. One investigation at a time bounds demo resource use. Follow `frontend/app.js` for streaming, rendering and citations. Untrusted question/CSV/model text is escaped. Old workflow reports are archived visibly and must be rerun.

The API and frontend share one Render service. The hosted machine runs the code; your laptop is not part of the request path. Docker specifies the Linux environment; local Docker is optional. The checked image runs as a non-root user and excludes `.env`. Runtime storage on free hosting is temporary.

## Evening: demonstrate the tradeoffs

Run the tests and screenshot evaluation from `MANUAL_STEPS.md`. Show a supported question, a cited result, AI-off behavior, a cached repeat and an unsupported forecast. Read [the audit](eval/results/screenshot-review/results.md), including the independent CSV checks and deliberately incorrect critic test.

Explain the composition calculation: calculate each subject's pooled average, weight those averages by each teacher's subject mix, and compare the benchmark gap with the observed gap. In the sample, Mr. Evans and Ms. Foster teach different subjects and share none. Their gap is 2.679 and the benchmark matches it by construction. The zero residual cannot establish that subject mix explains the gap or which teacher is better.

Study-hours and attendance comparisons are unadjusted correlations and high/low quartile-cutoff means. Tied values can produce groups larger than one quarter of the rows. Multiple records may describe the same student. A small correlation is not proof of no relationship; these calculations cannot establish causality or adjusted importance. Grade letters may encode the score itself and should not be called an explanatory driver.

A concise interview explanation:

> I built a bounded data-investigation application with separate investigator and critic prompts. The investigator chooses one validated analytical follow-up. Controlled SQL computes the results, and code builds a readable answer with evidence links. The critic adds advisory review. I tested against independent CSV calculations and injected API failures and wrong critic verdicts, so free API failures do not remove supported answers.

Be ready to explain why you chose this scope. Reliability, traceability and defensible computations matter more than claiming unrestricted autonomy. The tests support specific behavior; they do not prove arbitrary-language accuracy or guaranteed cloud uptime. To extend it, add one typed operation, its renderer and independent reference tests before making broader claims.
