# Final verification - release-v4.1

Date: 2026-12-07. Read the [complete release audit](../eval/results/release-audit/results.md) for issues, fixes, actual answers and limitations.

- **168 regression tests passed**, with one installed Starlette/httpx deprecation warning. Final cache/API follow-up checks also passed.
- **15/15 offline release questions passed** across five schemas, covering easy summaries, comparisons, hard explanatory questions, unsupported requests and ambiguous outcomes.
- **9/9 final live Groq cases passed** independent calculations and citation checks, with manual review of interpretation. There were 25 calls in final case records; focused retests bring total audit usage to 34 calls and 47,059 reported tokens. No paid upgrade or key rotation was enabled.
- Browser checks passed five sample choices, boolean measure selection, the real saved teacher answer and its overlap limitation, unsupported/ambiguous states, citations, history, HTML escaping and 390-pixel mobile layout. No JavaScript exceptions or horizontal overflow. Saved live traces were replayed for reviewed-report rendering; browser tests themselves did not call the model.
- The deployment image passed actual HTTP/SSE/history/trace and restricted Python checks under 512 MB, one CPU and no network. It runs non-root and contains no .env. Docker now installs the exact tested Linux versions from requirements-linux.lock.

The teacher report now distinguishes a matching benchmark from an explanation and states that teacher/subject differences cannot be separated for the selected pair. Total/count/rate questions get the requested statistic. Missing outcomes, label-like predictors, unsupported operations and uncertain selection are explicitly handled. Simple summaries save a planning request. Failed tools cannot create cached reviewed successes, and the final cache version invalidates earlier reports.

These checks demonstrate the supported portfolio workflow, not universal question accuracy, causal identification, unlimited free quota or hosting uptime. The critic can still make mistakes. No cloud deployment has been published; restart locally and follow [MANUAL_STEPS.md](../MANUAL_STEPS.md) to push, deploy and test the actual host.
