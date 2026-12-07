# Current update: plain-language answers v5.1

The main answer uses familiar words, short sentences and two-decimal display figures. Statistical methods, precise values, sample sizes and AI notes are in expandable sections. Important caveats stay in the main answer. Markdown export includes both the plain answer and cited technical details.

Verification: **182 regression tests passed** (one warning), **9/9 offline question checks passed**, and Chromium passed the collapsed-evidence layout, actual regional answer, citations, teacher warning, mobile layout/history, unsupported/ambiguous states and HTML escaping with no browser errors. The full test run took 286.56 seconds. The wrong-critic tests still preserve the answer and evidence. No additional model request stage or live API call was used for this wording change.

See [plain-language examples and traces](../eval/results/plain-language-review/results.md). Restart, press Ctrl+F5 and run a new question; the version change prevents reuse of old cached wording.

## Previous numerical and deployment verification (v5.0)

Date: 2026-12-07. See [the screenshot audit](../eval/results/screenshot-review/results.md) for the actual questions, reference values, fixes and live traces.

- **180 regression tests passed**, with one warning and no failures. Tests cover numerical references, exact screenshot answers, wrong critic verdicts, API failures/cooldowns, invalid output, cache invalidation, typed tools, scope refusals, API/SSE/history and corrupted-result withholding. The final complete run took 235.78 seconds in the Windows virtual environment.
- **9/9 offline screenshot cases and 9/9 live cases passed** across five datasets. The eight supported answers and the forecast refusal were identical with AI off/on. The live run used 11 Groq requests and 15,840 reported tokens, deliberately paced between batches; no tool errors occurred.
- **15/15 broader offline question cases passed**, covering easy summaries, comparisons, explanatory questions, unsupported tasks and ambiguous outcomes. Reference calculations use Python csv/statistics independently of the analytical SQL.
- Chromium passed a real regional-total investigation, all regional subanswers, a chart using totals, teacher overlap wording, evidence links, five samples, boolean selectors, unsupported/ambiguous states, mobile history/layout, HTML escaping and archived report warnings. No JavaScript exceptions or horizontal overflow at 390 pixels. Saved traces were replayed for teacher-result rendering; browser checks made no model calls.
- The final Linux image passed **eight real HTTP/SSE investigation cases across all five datasets**, history/trace export and restricted Python execution, with 512 MB memory, one CPU and networking disabled. It ran as a non-root user, contained no .env and made zero provider requests. The checked image digest was `sha256:1cdb368faab664d989dfd5bed6c0eb22b5860f3ea3ac57be2ff248a66c275a09`. Docker installs the pinned requirements-linux.lock.
- A scan of publishable files found no configured API keys/access tokens; .env is untracked. Old audit evidence was preserved separately from the new screenshot review.

The incomplete regional answer was caused by a false critic rejection. Published answers now come directly from typed calculations and include the requested subanswers; review notes cannot remove or change them. Investigator selection and independent advisory review remain two separate AI roles, with normally one or two requests and a hard three-attempt budget. No model writes numerical prose. Requests with no eligible explanatory columns are declined rather than answered with an unrelated average.

Reproduce the main checks from PowerShell:

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m eval.screenshot_review
# Optional real API quota use:
.\venv\Scripts\python.exe -m eval.screenshot_review --live
# Optional local deployment image check:
docker build -t lens:verification .
Get-Content -Raw scripts/check_deployment.py | docker run --rm --memory=512m --cpus=1 --network=none -i lens:verification python -
```

These are scoped verification results, not proof of arbitrary question interpretation, causal identification, unlimited free quota or uninterrupted hosting. The critic may still be mistaken. No cloud deployment or GitHub push was performed. Restart locally, hard-refresh and follow [MANUAL_STEPS.md](../MANUAL_STEPS.md) to publish and test the actual host.
