# Critic ablation results

Provider: **mock**. Repeats per case: 2. Seed: 42.

These are actual runs of the agent against generated CSVs. Mock results test wiring and deterministic policies; they are not real-model reasoning accuracy.

`root_cause_accuracy` is a limited planted-factor recovery proxy: exact structured factor name plus planted segment in a cited explanation. It does not prove that a temporal contrast or causal mechanism was established. Null cases succeed only with no explanatory claims. `false_conclusion_rate` counts wrong/null **causal** claims per retained claim; it does not detect all unsupported associations or wrong numbers. Always inspect traces and total causal claims (zero causal claims makes this metric trivially zero).

| Critic | Runs | Factor recovery | Repeat SD | False causal claims / all claims | Causal claims | Mean steps | Tool error rate | Mean provider attempts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| OFF | 12 | 33.3% | 0.000 | 0.0% | 0 | 3.00 | 0.0% | 6.00 |
| ON | 12 | 33.3% | 0.000 | 0.0% | 0 | 3.00 | 0.0% | 7.00 |

No critic benefit should be inferred from an unchanged result. Mock policies are deterministic, so zero repeat variance is expected. A single real-model repeat has unmeasured repeat variance, even though its displayed SD is zero.

| Case | Planted factor | Difficulty |
|---|---|---|
| sales | territory | A southern-region drop; promotion is correlated with the affected segment. |
| activity | release | A release effect; acquisition source is a distractor. |
| operations | machine | A slower machine; unrelated label and calendar dimensions. |
| confounded | severity | Queue is confounded with severity; within-severity queue effects are zero. |
| small_segment | none | Two noisy VIP observations; no planted population effect. |
| null | none | Balanced groups with identical outcome distributions; no planted effect. |

Full per-run metrics: `runs.csv`. Exact evidence, queries, critic reviews, token-free provider-attempt counters and reports: `traces/*.json`.

Run with a real free-tier provider: `python -m eval.ablation --provider groq --allow-network --repeats 1 --output eval/results/groq`. Use your own free API key; do not enable a paid plan. A completed run can consume roughly 70–100 provider requests for one repeat, plus retries.
