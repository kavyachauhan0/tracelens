# Current architecture: computed-answers-v5.0

The active path is bounded: profile -> baseline -> optional one follow-up -> arithmetic checks -> calculated answer -> optional advisory review. Models do not generate executable code or published numerical prose.

1. Load and profile the primary CSV in DuckDB. Type/name heuristics suggest columns; explicit selections override them. `question_scope.py` selects the statistic and declines unsupported requests before network calls.
2. Run controlled SQL via the validated tool registry and isolated workers. Results include finite denominators, missing counts and group coverage. At most 12 groups appear in the baseline, with truncated rankings labelled.
3. If needed, the investigator chooses one typed follow-up from actual baseline evidence. The local policy runs when AI is unavailable. Composition selections and multiple named factors are enforced. Invalid follow-ups preserve the baseline and mark the comparison limited.
4. `answering.py` checks arithmetic identities and formats a question-focused answer directly from typed results. Findings and per-sentence citations link back to actual observations. Inconsistent output is withheld rather than reported as valid.
5. The critic receives computed findings, answer sentences and their evidence, without the investigator conversation. Verdicts and reasons are advisory and visible in Activity. They cannot suppress facts or rewrite answers. Optional review failure changes the status note, not the calculated answer.
6. Stream SSE events, persist SQLite history and a version-2 trace containing the workflow version, and cache completed reviews. Old workflow reports are visibly archived in the UI. Cache keys include data fingerprints, selections, question, workflow and model configuration; entries expire after 24 hours and are capped at 50.

Simple summaries use one critic call; explanatory questions normally use investigator plus critic calls. The shared hard ceiling is three attempts including schema repair. Requests have at most 12 seconds each by default. Rate-limit retry loops/provider switching are disabled on this path, and a process-local cooldown prevents repeated failures. AI-off mode makes zero calls and computes real results.

Composition uses pooled control-level means weighted by each group's observed control distribution. It reports the observed gap, benchmark gap, arithmetic residual, missing/excluded rows and overlap. No common control levels prevents separation of group/control effects. Sole-contributor cells may reproduce the gap by construction. A zero residual is not a causal explanation. Boolean rates use percent and gaps use percentage points.

Factor screening checks up to five numeric/categorical fields. Numeric results include Pearson correlation and quartile-cutoff contrasts; ties are retained. Categorical contrasts require at least five finite records per eligible group. Potential outcome-band labels are excluded from explanatory findings and retained as method notes. These are unadjusted descriptive associations, not fitted regression or independent predictor importance.

The frontend and API share one service, with optional CORS for a separate Vercel frontend. One investigation and one Uvicorn worker are intentional demo limits. SQLite, DuckDB, uploads, traces and cache are temporary on free Render hosting. The checked image uses pinned Linux dependencies, non-root execution and no embedded `.env`.

Restricted Python, generic read-only SQL, statistics and plotting tools remain tested developer capabilities. The active public workflow uses fixed operations on the primary CSV and does not join secondary uploads automatically. Previous evaluation directories describe earlier versions; current evidence is in `eval/results/screenshot-review/`.
