# Actual bounded workflow integration checks

Date: 2026-12-07. Provider: Groq, model `openai/gpt-oss-20b`. Bundled ecommerce CSV: 600 rows. Question: How does total_amount vary by region, and could order mix explain the difference?

| Check | Status | API attempts | Reported input/output tokens | Seconds | Tool errors | Findings |
|---|---|---:|---|---:|---:|---|
| Fresh investigator + critic | finished | 2 | 2,229 / 421 | 6.48 | 0 | 3, all critic accepted |
| Same unchanged request, cache | finished | 0 | no API request | 1.08 | 0 | same 3 cached findings |

The fresh investigator chose a composition analysis using `product_category`, after inspecting the baseline. Both requests succeeded without retries or cooldown waits. Regional means were West 495.578627 (n=102) and North 635.858443 (n=167). The observed gap was 140.279816; the pooled-category composition gap was 72.749421, leaving 67.530394. Claims explicitly describe this as a non-causal benchmark.

The complete fresh summary and version-2 trace are in this directory. The cache replay is in `../bounded-cache/`. Only synthetic/sample data and provider-reported usage are saved; credentials are excluded. These are integration observations on one question, not a general accuracy benchmark, a guarantee of future quota availability, or verification of account billing tier.
