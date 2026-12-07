# TraceLens verification

The renamed and cleaned project passed the following checks:

- **193 regression tests passed**, with one dependency warning, in the existing Windows virtual environment. This covers numerical references, input validation, typed/isolated tools, provider failures, wrong critic verdicts, caching, API/SSE/history, scope handling and explanation depth.
- **Nine sample questions** have independent CSV/statistics reference checks. The checked snapshot is [current-summary.json](../eval/results/current-summary.json), with detailed report/trace examples under [explained-answer-review](../eval/results/explained-answer-review/results.md). Fresh CLI outputs go to ignored data/evaluations/.
- **Browser checks passed** TraceLens branding, API title, regional totals, teacher overlap explanations, evidence navigation and 390-pixel mobile layout. Public screenshots were regenerated from the renamed app. No JavaScript errors occurred.
- **The final Linux image passed eight real HTTP investigation cases across all five datasets**, plus SSE/history/trace export and restricted Python checks, under 512 MB, one CPU and no networking. It runs non-root and contains neither .env nor the private .local guide. Checked image: sha256:74b9c1734682b66cd0bfeeb0dcc958996afbcf2dcd3659d8c3d8a71685a2b2e9.
- The private offline revision guide passed checks for 22 sections, 18 expandable interview answers, search, theme switching, print-state restoration and mobile layout. It made zero network requests. Git and Docker exclude .local/.
- The configured-credential scan of existing Git history passed; .env has never been tracked. Current publishable files are checked again before the local cleanup commit.

## What the evaluations establish

The reference calculations use Python csv/statistics independently of the analytical SQL. Checks include means, medians, sums, counts, missing percentages, regional shares, correlations, quartile groups, composition benchmarks and known evidence references. Tests also intentionally reject every claim with a fake critic and confirm that calculated answers survive unchanged.

A historical real-Groq smoke run checked nine cases using 11 requests and 15,840 reported tokens; the compact evidence is [provider-integration.json](../eval/results/provider-integration.json). It used an earlier answer workflow and is integration evidence, not a current general accuracy benchmark. No new live API quota was used for renaming or cleanup.

Earlier prompts, error screenshots, obsolete state/evaluation modules and duplicate historical traces were removed from the current tree. Necessary source, tests, five synthetic samples, current evidence, dependency files and deployment configuration were retained. Earlier versions remain in Git history.

These results support the documented descriptive demo. They do not prove arbitrary question interpretation, causal identification, professional security review or guaranteed free-host availability. No GitHub push or cloud deployment was performed automatically.

See [MANUAL_STEPS.md](../MANUAL_STEPS.md), [GITHUB_UPLOAD.md](../GITHUB_UPLOAD.md) and [DEPLOYMENT_CHECKS.md](../DEPLOYMENT_CHECKS.md) to publish and verify the actual host.
