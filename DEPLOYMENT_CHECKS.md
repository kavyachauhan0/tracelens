# Five sample checks before deployment

Use the built-in sample for each question. Set all three optional column selectors to Auto from question / none before starting. Use a new investigation, not an older history entry. Exact wording may vary; the facts and cautions below should match. Each answer should have a working evidence link.

## 1. Students - factor comparison and explanation

Question: How are study hours and attendance associated with scores? Compare the highest and lowest quartile groups and explain the limitations.

Expected: The group with higher study hours averages 72.84 for score, versus 66.47 in the lower group (about 6.36 higher, based on unrounded values). Higher/lower attendance groups average 69.38 and 68.77 (about 0.61 higher). Study hours show a clearer pattern than attendance in these separate checks. The explanation should describe roughly top-quarter/bottom-quarter groups, equal-value ties, and that these findings do not prove causation or separate effects. Exact cutoffs and sample sizes remain in supporting evidence.

## 2. Ecommerce - totals and largest contributor

Question: What is the total total_amount by region? Which region contributes the most?

Expected overall total: 334,011.09. North contributes the most: 106,188.36, about 31.79% of the total.

| Region | Total |
|---|---:|
| North | 106,188.36 |
| East | 78,083.68 |
| South | 60,966.24 |
| West | 50,549.02 |
| Central | 38,223.79 |

The response must use totals, not average order amounts, and include all five regions.

## 3. Support - missing data and denominator

Question: How many tickets have missing resolution_time_hours, and what percentage of all tickets does that represent?

Expected: 139 of 500 tickets are missing resolution time, or 27.8%. Missing values must not be treated as zero-hour resolutions. The answer must use all 500 tickets as the percentage denominator.

## 4. Churn - boolean outcome rate

Question: What percentage of subscriptions have churned?

Expected: 159 of 700 subscriptions have churned, or 22.71%. The result should be presented as a percentage, rather than the raw decimal 0.2271 or a count of all subscriptions.

## 5. Traffic - ranking and causal limits

Question: Which Traffic Source has the highest average Conversions? Does this establish that the source causes more conversions?

Expected: Paid Ads has the highest average Conversions at 125.22. This does not establish that Paid Ads caused the difference. The explanation should say that source averages come from their own records and other differences between those records could matter. It should not call Paid Ads a proven cause or claim a statistically significant effect.

These are numerical and interpretation checks against the bundled CSVs, not exhaustive tests of arbitrary uploads or hosting availability. Current reference evidence: eval/results/explained-answer-review/offline/results.json.
