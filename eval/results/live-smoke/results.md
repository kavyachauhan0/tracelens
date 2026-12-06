# Live Gemini integration check

Date: 2026-12-06. One small synthetic question, not a quality benchmark or critic ablation.

The initial live check found a real SDK incompatibility: the older OpenAPI `response_schema` field rejected the discriminated next-action union's `oneOf`. Fixed the Gemini adapter to use `response_json_schema`, preserve free-form tool parameters and references, and normalize discriminators/defaults/single-value enums. Added an offline test using the actual SDK config parser.

| Check | Before fix | After fix |
|---|---|---|
| Status | failed at next-action schema | finished |
| Provider method attempts | 3 (includes rejected SDK invocation) | 7 |
| Tool calls | 0 | 1 SQL query |
| Tool errors | 0 | 0 |
| Accepted cited claims | 0 | 1 |
| Duration | 10.68 s | 36.29 s |

Ground truth: three north rows (100.5, 99.5, 101.5), three south rows (50.5, 49.5, 51.5). Expected means: **100.5 versus 50.5**, each **n=3**. The actual agent computed those means through SQL, cited step s1, and its claim passed independent batch critic review. Model: the configured `gemini-3-flash-preview`; automatic Groq fallback was disabled for this check. The after-fix trace includes the exact query, result and critic verdict.

This verifies a real provider integration on one simple descriptive task. It does not establish general root-cause accuracy, causal validity or a critic performance gain. The six-case ON/OFF quality comparison remains the separately labeled mock benchmark. Current results do not support a general accuracy claim.

See the sanitized `before-fix/` and `after-fix/` JSON artifacts for actual outcomes. No API keys or private uploaded data are included. Provider quota was used; no paid hosting resources were created.
