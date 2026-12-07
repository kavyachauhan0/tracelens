# Current architecture: release-v4.1

Lens uses a bounded observe -> choose -> execute -> review workflow. The previous open-ended loop was removed from the active path because its multiple mapping, hypothesis, planning and report requests exhausted free quotas too quickly.

1. Load/profile the selected primary CSV in DuckDB. Column-name/type matching suggests a numeric measure and dimension; explicit UI selections override the heuristic.
2. Compute an overall and grouped baseline with controlled SQL. The finite-value denominator, total rows, summary statistics and displayed-group cap accompany every result.
3. If AI is configured and available, send compact column metadata and the baseline to the investigator. Its typed choice is finish, another group comparison, a composition benchmark, or correlation. Execute at most one follow-up through the validated tool registry; factor screening can compare up to five measurements/categories in one bounded operation. Broad factor questions cannot finish with subject/region averages alone. Bad column choices produce an error observation without discarding the baseline.
4. Format factual claims from the actual results in Python. The investigator then drafts a direct answer from those facts, with per-sentence finding IDs. Provenance/numeric checks discard unknown citations or invented numbers before review.
5. The independently prompted critic reviews the computed findings and proposed answer sentences against cited observations, without the investigator conversation. Only accepted AI answer sentences are published; unavailable AI uses a clearly labelled local explanation. Accepted findings have separate review status; flagged findings and raw measurements remain inspectable. A missing critic is explicitly labelled.
6. Stream events, save SQLite history and a version-2 JSON trace, and cache reviewed results for the same immutable dataset/question/selections/configuration.

Normally two or three model requests are made: simple non-mean summaries skip planning; other requests use planning, answer drafting and independent review. Four attempts is the shared ceiling including schema repair. Each request is capped at 12 seconds by default. Quota retries/provider switching are disabled on this path. A provider cooldown prevents repeated failed requests; failure falls back to local computations rather than a mock model answer. Disabling AI makes zero network requests.

Composition uses pooled control-level means weighted by each group's own observed control distribution. It reports observed, expected composition and remaining gaps, sample counts and excluded rows. This is a descriptive benchmark, not an adjusted treatment effect or proof of a cause. Pearson correlation uses finite pairs across the full dataset. The baseline displays up to 12 groups ordered by row count; when capped, extrema are only among displayed groups.

The frontend and API share one service by default. A separate Vercel UI needs the Render API URL and explicit allowed CORS origin. One active investigation per process and one Uvicorn worker are intentional demo limits. SQLite, DuckDB, traces and the small atomic JSON cache are ephemeral on free Render hosting. The cache is capped at 50 entries with a 24-hour TTL and content-fingerprint invalidation. Cooldowns are process-local.

Existing restricted Python, generic read-only SQL, statistical and plotting tools remain tested developer capabilities. The public bounded workflow uses fixed operations. It analyses the primary CSV; uploaded secondary files are not automatically joined. Original audit and prior workflow evaluation directories are historical, not claims about this version's accuracy.

## Release safeguards

`question_scope.py` selects the requested statistic and declines unsupported requests without spending model quota. Missing/unmatched outcomes require an explicit measure. Boolean outcomes use an explicit percentage scale and count of true records. Generic identifiers are excluded from automatic outcome/factor selection.

Composition returns shared-control support and contributor warnings. No overlap prevents separation; sole contributors produce circular benchmarks. Outcome-band categories are flagged as potential leakage. Review-rejected facts cannot support displayed AI sentences. Computed context preserves a requested observed gap, and essential identifiability warnings survive model omissions. Numeric checks allow correct display rounding and repair only citations to existing calculated facts; they do not invent calculations. Percentage-point units are corrected before independent review.

Lossless row-array compaction reduces prompt size. The one local follow-up choice is reused; controlled SQL snapshots only the primary dataset. Direct non-mean summaries skip the planning call. Failed tool results are not cached as reviewed successes. Workflow-version changes invalidate earlier cached reports. `requirements-linux.lock` pins the actual verified Linux dependency set for Docker.
