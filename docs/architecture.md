# Architecture and boundaries

Read [the README](../README.md) for the diagram and [the learning guide](../LEARNING_GUIDE.md) for an annotated walkthrough.

## Components

- FastAPI owns uploads, one active background investigation, live SSE events and bounded history.
- DuckDB stores uploaded tables and a persistent dataset catalog. Profiles derive roles from data types and value shape, not domain-specific column lists. A unique integer measurement can be mistaken for an identifier and a repeated integer measure can resemble a category; the real planner receives actual types and can select columns appropriate to the question. The UI exposes the profile.
- The investigator uses typed `tool_call`, `revise`, and `final` actions. Every next-action prompt includes all previous bounded analytical results and feedback. Short rationales are traceable; hidden model reasoning is not requested or recorded.
- A revision needs a known hypothesis plus successful analytical evidence IDs for supported/refuted status. Execution success itself does not change confidence.
- Canonical report claims are the only source of displayed findings. Invalid references are discarded. The independent critic accepts/rejects/requests evidence in one batch. Only accepted claims remain when enabled.
- JSON traces are the durable local record; SQLite stores events/report for the history API. Filesystem data is temporary on the selected free cloud host.

## Boundaries and defaults

| Resource | Default boundary |
|---|---|
| Upload | 5 MiB per file; up to 4 selected files; 20 retained datasets |
| Investigations | One active run; one Uvicorn worker |
| Steps / tools / errors | 6 / 4 / 3 |
| Overall investigation | 360 seconds, including setup/report/critic and free-tier waits |
| Provider | 35-second awaited request timeout; 4 retry attempts per provider; total 16 provider attempts across investigator and critic |
| Critic follow-ups | At most 1 evidence request round |
| SQL | Selected-table snapshots; DuckDB external access/extensions disabled; 96 MiB engine memory; 100 returned rows |
| Restricted Python | At most first 5,000 rows; immutable mapping/tuples; AST/import/builtin allowlist |
| Worker | 10-second parent wall timeout; JSON output capped at 24,000 bytes |
| Linux worker | CPU limit and address-space limit (256 MiB Python / 1 GiB SQL virtual space); no file writes through the calculation language |
| History | At most 50 retained records and corresponding application traces |

Settings are editable in `app/config.py` or environment variables. Internal fixed statistical queries can transfer up to 2 MB of capped sample values from the worker to trusted service code; their LLM-facing result remains capped. CSV profiling and fixed NumPy/SciPy/matplotlib processing are trusted application operations; generated SQL and restricted Python run in separate processes. Parent CSV parsing/profile work is not a separate OS sandbox and shares the service memory bound.

This is process isolation plus a restricted language and DuckDB configuration, not a container-per-request or general code execution service. A subprocess does not itself remove the OS user's privileges. Python's AST contract removes the file/network/object capabilities, the child environment omits provider secrets, and SQL operates after external access is disabled. Windows uses the same language boundary and parent timeout but lacks the Unix resource limits. Do not expose arbitrary `exec` or expand the AST/import allowlist casually.

## Failure handling

Tool failures become observations with summaries. The planner sees the failed query and can change it; duplicate queries become visible errors. Tool errors, tool calls, steps, provider requests and wall time all have caps. The planner sees the remaining budget. Provider attempts are reserved for report writing and critic review: hitting an analysis limit stops tools but still produces an inconclusive partial report from accepted existing evidence when the reserved calls are available. Rejected or still-pending claims remain withheld. Schema mismatches get one repair attempt. Known daily-quota exhaustion is shown as an actionable message and is not retried. Transient provider failure follows bounded exponential retries and optional Gemini-to-Groq fallback; SDK-level Groq retries are disabled so attempt counters are accurate.

If a critic response omits a claim, duplicates its verdict, fails validation, or is unavailable, that claim is withheld. Pending evidence gets one extra investigation round by default. Rejected claims never become displayed findings. An overall interruption is recorded as a trace step even if its tool did not return before the deadline.

A provider SDK running in a background thread may finish after an async cancellation; SDK request deadlines and the total request budget bound this. A tool subprocess is killed by its parent timeout; trusted profile or plotting work is not forcibly killed when the async loop expires. These are intentional limits of a small single-service design.

## Remaining analytical limits

Citation checks validate provenance rather than numeric entailment. Critic judgments can be wrong. Multiple comparisons, nonrepresentative first-N samples, restricted group outputs, missing time baselines, join multiplicity, and unmeasured confounders can still invalidate interpretations. Ordinary observational CSVs rarely establish causal identification. The confidence labels are not calibrated probabilities.

The mock policy tests integration and never substitutes for a failing real provider. Synthetic evaluation ground truth remains in `eval/`; it is not supplied to the investigator. Factor/segment recovery and wrong causal-factor rates are limited proxies. Their actual run outputs and limitations are recorded together.


## Free-tier request handling

`prompt_context.py` removes redundant schema metadata and duplicated state/query copies. Profile views retain column identity/type/role/statistics and a few labelled category examples. SQL evidence uses a column list plus row arrays, preserving every returned value. Full profiles and original result objects remain in the trace. `ReportDraft` asks the model only for claims/limitations, leaving display fields and trace copies to deterministic Python. Critic batches share a step-ID evidence map rather than repeating the same query result for each claim.

Groq output defaults to 2,048 tokens; GPT-OSS models use low reasoning effort. Temporary 429 errors carry parsed Retry-After/token-reset/body durations. Waits happen outside individual request timeouts, but inside the overall investigation timeout. Repeated temporary limits wait for a longer reset interval, bounded at 75 seconds per retry. Daily exhaustion and individually oversized requests are not retried as minute-window problems. Exhausted retry errors explicitly say the run is no longer resuming automatically.

Investigator/critic share progress callbacks, which publish cooldown/resume events to live SSE, stored history and traces. Ten-second SSE heartbeat comments keep the connection active while awaiting a reset. Provider metrics record actual request attempts and reported input/output token usage on successful Groq responses; failed-response usage can be unknown. A tool-call cap does not block a final decision or cited revision; an attempted extra tool is blocked and the report is finalized from reviewed evidence.
