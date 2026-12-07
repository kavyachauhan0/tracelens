# Plain-language answers: v5.1

The main answer now uses short sentences, familiar words and figures rounded to two decimal places. Exact results, group sizes, cutoffs, methods and AI review notes remain available in expandable sections. Important cautions about cause, unfair group comparisons and missing data stay in the main answer.

No new AI summarization call was added. Answers still come from controlled calculations. The workflow version changed so old cached wording is not reused.

All 182 regression tests passed (one warning). All nine screenshot questions passed the offline reference checks, including the underlying statistics and citations in `answer_details`. Chromium passed the actual regional investigation, collapsed detail sections, evidence links, teacher warning, unsupported/ambiguous states, HTML escaping, history and a 390-pixel mobile layout with no browser exceptions. No live API quota was used for this wording update.

## Examples

| Question | Main answer |
|---|---|
| What is the average score, and which subject has the highest average score? | The average score is 69.42. English has the highest average score: 70.43. |
| How many tickets have missing resolution_time_hours, and what percentage of all tickets does that represent? | 139 of 500 records are missing resolution time hours (27.8%). |
| What percentage of subscriptions have churned? | 22.71% of records are marked churned (159 out of 700). |
| Which Traffic Source has the highest average Conversions? Does this establish that the source causes more conversions? | Paid Ads has the highest average Conversions: 125.22. This doesn't prove that one causes the other. Other differences between the groups could matter. |


The full question results and per-run traces are in [offline/results.json](offline/results.json). More precise numbers remain in evidence; rounding in the main answer is only for readability. Tests also inject a critic that rejects every statement and check that it cannot change the calculated answer.

Restart the server, press Ctrl+F5 and run the question again. No environment values or dependencies need changing. See [MANUAL_STEPS.md](../../../MANUAL_STEPS.md).
