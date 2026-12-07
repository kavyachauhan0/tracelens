# Final release audit

Date: 2026-12-07. Free-key Groq model: `openai/gpt-oss-20b`. These are bundled sample/synthetic datasets, not private user uploads.

## Results

- Offline: 15/15 questions passed independent numerical, scope and citation checks.
- Live: 9/9 final cases passed across five datasets. Answers were also read for relevance and overclaims.
- Full regression suite: 168 tests passed. Final cache/API follow-up was checked separately.
- Browser: five sample choices, boolean measures, saved real teacher answer, mandatory overlap caveat, unsupported/ambiguous states, citations, history, escaping and mobile layout passed.
- Linux container: actual HTTP/SSE/history/trace/restricted-worker smoke check under 512 MB, non-root, without network or embedded .env passed.

| Dataset | Level | Question/check | Final answer status | Calls | Seconds |
|---|---|---|---|---:|---:|
| student_grades | medium | student_factors | answered | 3 | 4.73 |
| student_grades | hard | teacher_overlap | limited | 3 | 5.23 |
| ecommerce_orders | easy | order_total | answered | 2 | 3.78 |
| ecommerce_orders | hard | order_mix | answered | 3 | 4.48 |
| support_tickets | easy | support_missing | answered | 2 | 3.16 |
| subscription_churn | easy | churn_rate | answered | 3 | 3.57 |
| website_traffic | medium | traffic_sources | answered | 3 | 3.2 |
| support_tickets | hard | support_factors | answered | 3 | 4.17 |
| subscription_churn | hard | churn_mix | answered | 3 | 4.74 |

## Issues found and repaired

1. **Confounding and circular composition benchmarks.** Teacher and subject had no shared levels for the reported contrast; a zero residual was being called a complete explanation. Tools now calculate overlap/shared support, flag sole contributors, require a limitation and prevent full-explanation overclaims. The corrected teacher answer is explicitly limited.
2. **Wrong summary statistic.** A question asking for a total or a missing-value count could receive a mean. Explicit statistic parsing now supports mean, median, total, record count, positive boolean count, minimum/maximum and missing count/percentage. Simple non-mean summaries skip the planning request.
3. **Unsupported binary outcomes.** Boolean churn was rejected as a numeric measure. It now uses an explicit true-outcome percentage scale, valid denominator and positive count. Percentage gaps are formatted as percentage points before critic review.
4. **Unsupported or ambiguous requests.** Forecasts, date filters and other unimplemented operations could produce an unrelated all-row summary. They now receive a clear no-analysis scope response. Unmatched outcomes ask for an explicit measure rather than silently selecting the wrong column. These paths make zero model calls.
5. **Incomplete local explanations.** A successful mix calculation could be followed by a fallback paragraph that ignored it. Local narration now uses the actual follow-up. Mixed factor screening includes numeric and categorical candidates instead of overlooking priority when a numeric field exists.
6. **Outcome-label leakage.** Categories that partition the outcome into ordered bands, allowing tied boundaries, are flagged as possible outcome definitions and withheld from external-driver rankings. This is an explicit heuristic, not proof of derivation.
7. **Answer validation and coverage.** Correct display rounding is accepted, an existing computed fact can repair a missing citation, and invented values remain withheld. AI answer sentences require accepted supporting findings. A measured context sentence preserves the observed gap when drafting drops it. Inline c1 markers are removed in favour of clickable evidence links.
8. **Efficiency and repeatability.** Evidence rows are compacted losslessly, one local follow-up choice is reused, isolated analytical workers copy only the primary dataset, failed tool runs are not cached as reviewed successes, and cloud dependencies are pinned to the tested Linux environment. The final workflow version invalidates earlier cached reports.

## Verification method and usage

Independent Python CSV/statistics calculations checked means, totals, medians, counts, missing values, binary rates, correlations, quartile comparisons, categorical means and pooled composition benchmarks. Scope expectations were declared independently of the selected model output. Finding/evidence references were checked. Manual reading caught interpretation problems beyond numeric matching. The critic was not used as a ground-truth grader.

The nine final records contain 25 provider requests. Including focused retests, the complete live traces record 34 requests and 47,059 reported input/output tokens. Individual final cases took 3.16-5.23 seconds locally, excluding deliberate pacing between cases. The pacing respected the shared free token window; no key rotation or paid upgrade was used.

Earlier attempts and focused retest traces are retained for transparency. Final records are `live/results.json`; offline records are `offline/results.json`. Two evaluator issues were corrected: matching the valid phrase "cannot be separated", and treating a secondary mention of missing records as a requested missing-count calculation. These are not general reasoning-accuracy scores.

## Remaining boundaries

This is a bounded descriptive portfolio demo, not a causal inference or forecasting system. It uses at most one follow-up and up to five candidate factors. Automatic question parsing and leakage detection are limited heuristics. No regression, significance tests, arbitrary row/time filters or automatic joins are claimed. Repeated entities are records rather than independent samples. Public history is shared and free-host storage/cache is ephemeral. Model review remains fallible; the test matrix does not prove every possible answer correct.

Ready for portfolio deployment within this documented scope. Cloud publication, account configuration and actual-host smoke testing remain manual; see MANUAL_STEPS.md. No cloud resources were created during this audit.
