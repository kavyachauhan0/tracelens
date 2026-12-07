# Screenshot review: computed-answers-v5.0

Reviewed 2026-12-07. These are the nine questions supplied with the user screenshots. The active workflow has been simplified so code builds the published answer from typed calculations; AI selection/review remain optional.

## What was wrong

The regional-total screenshot was incomplete. The critic incorrectly claimed that regional evidence was absent, then its verdict suppressed the regional answer. The data already contained the correct totals. The study/attendance run also mixed in unrelated comparisons and made a label-exclusion warning look like a disputed numerical result. The other displayed numerical results were consistent with the supplied CSVs, including the important teacher/subject overlap warning. The forecast refusal was appropriate.

## Repairs

- Remove the model answer-writing stage and model veto over calculated facts. Keep an investigator for one bounded follow-up and an advisory critic with a separate context.
- Build complete natural-language answers with step citations from measured results. Regional totals include every region, the largest contributor and its share.
- Preserve explicitly named study/attendance factors, separate excluded-label method notes, and use the requested statistic for charts.
- Check arithmetic identities before publishing; withhold malformed/inconsistent results. Distinguish percentages from percentage-point differences.
- Archive older workflow reports visibly and invalidate their cache keys. Unsupported requests contain an explicit scope notice rather than empty analysis tables.
- Normally one or two requests, maximum three including repair; no quota retry storm or model-written numerical prose.

## Reference results

| Question | Result checked independently from CSV |
|---|---|
| Student average/highest subject | Overall 69.424; English 70.433 |
| Study hours and attendance | Study high/low means 72.836 / 66.474, n=125 / 115, r=0.330; attendance 69.378 / 68.773, n=115 / 115, r=0.059; ties retained |
| Teacher/subject benchmark | Observed gap 2.679, benchmark 2.679, residual 0; no shared subjects for the selected pair, so the matching benchmark is circular and cannot establish effectiveness |
| Regional totals | Overall 334,011.09; North 106,188.36 (31.792%); East 78,083.68; South 60,966.24; West 50,549.02; Central 38,223.79 |
| Regional product-category mix | North 635.858 vs West 495.579; gap 140.280; benchmark 72.749; arithmetic residual 67.530; descriptive only |
| Missing ticket resolution | 139/500 missing = 27.8% |
| Churn rate | 159/700 true outcomes = 22.714% |
| Traffic-source average | Paid Ads highest at 125.222; observational ranking does not establish causation |
| Next-month prediction | Unsupported; no analysis or API request |

## Live and offline evidence

All nine screenshot cases passed locally and in the live integration evaluation. The eight supported answers were byte-for-byte identical with AI off and on; the unsupported forecast response was also identical. The live cases used 11 Groq requests and 15,840 provider-reported tokens. Total execution time within cases was 29.63 seconds, excluding deliberate waits between cases to respect the free token window. No tool errors occurred. These measurements describe this run, not a promise about future latency or account quotas.

Each numerical check uses Python csv/statistics reference calculations independently of the controlled DuckDB SQL. It checks means, medians, totals, counts, extrema, missing percentages, regional shares, factor correlations/quartiles, pooled benchmarks and citation validity. Coverage assertions also require the requested subanswers rather than accepting any plausible numeric sentence.

The final complete regression run passed 180 tests (one warning, no failures). The broader 15-question offline suite passed across all five datasets, including easy, hard, unsupported and ambiguous questions. Regression tests deliberately reject every fact with an incorrect critic: the complete answer and its citations remain unchanged. Additional tests cover five-factor answer coverage, boolean gap units, corrupted result withholding and refusing factor questions when only identifier/date fields are available.

| Screenshot case | Live outcome | API calls | AI status |
|---|---|---:|---|
| students_average | pass | 1 | reviewed |
| students_factors | pass | 2 | reviewed |
| teachers | pass | 2 | reviewed |
| region_totals | pass | 1 | reviewed |
| region_mix | pass | 2 | reviewed |
| missing_tickets | pass | 1 | reviewed |
| churn | pass | 1 | reviewed |
| traffic | pass | 1 | reviewed |
| forecast | pass | 0 | not_requested |


Raw evidence: [live results](live/results.json), [offline results](offline/results.json), [broader offline results](general/offline/results.json). Each result names an investigation ID with a matching JSON file in that directory's traces folder. Earlier release-audit results are historical and have been preserved.

## Reproduce

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m eval.screenshot_review
# Optional, consumes provider quota and deliberately waits between batches:
.\venv\Scripts\python.exe -m eval.screenshot_review --live
```

The deployment image passed eight real HTTP investigation cases across all five datasets plus SSE/history/trace and restricted-Python checks as a non-root user with 512 MB, one CPU and no network. The image contains no .env. Chromium checks passed a real regional investigation, all five regional totals, the total-based chart, teacher overlap wording, evidence navigation, mobile history/layout, HTML escaping, unsupported/ambiguous states and old-report warnings, with no browser exceptions.

These checks support the documented descriptive workflow. They do not prove arbitrary question interpretation, causal effects, unlimited free quota or uninterrupted hosting. AI reviews may be wrong. No cloud deployment or GitHub push was performed; follow MANUAL_STEPS.md to publish.
