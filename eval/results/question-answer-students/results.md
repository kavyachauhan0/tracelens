# Actual question-focused answer integration

Date: 2026-12-07. Groq model: `openai/gpt-oss-20b`. Bundled student CSV, 450 exam records. Exact question: What is associated with higher student scores?

The investigation screened study hours and attendance, computed correlations and bottom/top-quartile score comparisons, drafted a natural-language answer, then independently reviewed the answer and four supporting findings. The critic accepted all three answer sentences and four findings.

Actual answer:

> Higher study hours per week are associated with higher student scores. Students in the highest study-hours quarter (at least 8.3) averaged 72.836, 6.362 points above those in the lowest quarter (at most 3.5). Attendance shows a much weaker link, with a 0.605-point difference between top and bottom quarters.

The answer's three sentences cite the actual factor-analysis step `s2` through their supporting finding IDs. The report separately states that these unadjusted associations do not establish causation, and that counts are records, not independent people. The quoteblock normalizes Unicode punctuation from the actual saved answer.

The run finished in **5.75 seconds**, using **three successful requests**, **3,255 input + 662 output tokens**, two controlled analyses and zero tool errors. Complete report, provider usage and evidence are in `summary.json` and the version-2 trace in `traces/` with workflow `question-answer-v3`.

This is a real integration example, not a claim of general reasoning accuracy or unlimited free quota. No cloud deployment was published.
