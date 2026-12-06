# Budget exhaustion regression

Date: 2026-12-06.

## Observed failure

The user's ecommerce question was: ?How does total_amount vary by region, and could order mix explain the difference?? The saved run executed eight tool calls (seven successful, one restricted-Python failure), then reached the action budget. It never chose `final`, and the old budget-exit path constructed an empty report without invoking either the report writer or critic. Successful computed evidence was retained in the trace but was not turned into findings. The Python failure was a forbidden `for` statement; the model subsequently recovered with SQL, including correction of a logically inflated earlier query.

## Change

Planning prompts now include remaining actions/tool/provider budgets and guidance to finish after a focused comparison and alternative-explanation check. The loop preserves provider attempts for a report and critic. When an analysis limit is reached, it stops tools and uses the remaining calls to draft and review existing evidence. The final report remains explicitly inconclusive with low confidence; accepted descriptive findings survive. Claims needing more evidence or rejected by the critic are withheld. No extra tool rounds or speculative conclusions are added at the boundary. Previously accepted claims also survive interruption during a follow-up.

The UI labels a budget-limited report containing accepted claims as **Partial findings**. Python tool descriptions/errors clearly say that loops, set(), methods and mutation are unavailable, and recommend SQL for grouped calculations.

## Verified offline

Regression tests use a provider that repeatedly requests valid analyses but never finishes. They cover step/tool/provider limits, critic acceptance/rejection/evidence requests, disabled critic and no-evidence cases. An actual browser run against a mock server with MAX_ITERATIONS=1 produced one cited descriptive finding, low confidence, an inconclusive conclusion and the Partial findings status. Citations, mobile history, escaping and layout passed with no browser exceptions or horizontal overflow. `mock-partial-trace.json` is the actual trace from that mock run; it is not a real-model performance result. Screenshot: `docs/screenshots/partial-report.png`.

## Live retest limitation

The exact question was rerun with the configured Gemini provider. It executed two successful SQL queries and then returned HTTP 429, reporting the project's free daily limit of 20 requests. The fresh live report could not be validated because the free quota was exhausted. No further live calls were made. `live-retest.json` records this failed retest; it must not be presented as a successful real-model result.

Daily quota errors now have a short, actionable message and are not retried as though they were transient. Users can wait for reset or deliberately configure another free provider. The previously saved failed history entry is unchanged; a new investigation is required to exercise the corrected code.

Final validation: **121 offline tests passed**; JavaScript syntax and the one-step desktop/mobile browser regression passed. The live retest remains quota-blocked as recorded above.
