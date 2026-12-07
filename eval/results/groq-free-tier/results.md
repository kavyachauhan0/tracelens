# Actual Groq free-tier recovery checks

Date: 2026-12-07. Provider: Groq; model: openai/gpt-oss-20b. These are individual live integration checks, not a controlled accuracy ablation.

| Run | Outcome | Accepted claims | Tool calls | Tool errors | Provider attempts | Cooldowns | Reported tokens | Elapsed |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| long-budget | budget_exceeded | 4 | 7 | 0 | 19 | 6 | 41144 | 323.6 s |
| focused-budget | budget_exceeded | 3 | 4 | 0 | 12 | 3 | 21431 | 148.64 s |
| descriptive | finished | 5 | 1 | 0 | 7 | 1 | 9695 | 54.78 s |

The first question was the same ecommerce order-mix question that failed before any tool could execute in the user screenshot. The long-budget run used eight actions and eventually returned four accepted partial findings; the critic rejected an unsupported causal claim. Its long runtime motivated smaller default budgets.

The focused-budget run used the new six-action/four-tool defaults. It returned three accepted descriptive findings and withheld an unsupported/insufficiently tested explanation. It remains explicitly inconclusive about whether order mix explains the difference. This is a valid partial result, not a successful causal identification.

The descriptive question asked only which region had the highest average total_amount and for regional means/sample sizes. It finished normally: one SQL query, five critic-accepted findings, no tool errors. North had mean 635.8584431137721 across 167 orders; the other reported regional means/counts match the actual tool result. This run recovered from a provider-requested ~45-second cooldown during reporting.

Token counts are usage returned by successful Groq responses; failed attempts may have unreported usage. Provider attempts include retries. Cooldown seconds in the traces are scheduled waits. No account upgrade, new paid resource, alternative key, or fabricated replacement answer was used.

The runs are sequential, have different questions/budgets, and do not establish an accuracy comparison or latency guarantee. Free per-minute and daily quotas remain applicable. Raw summaries, queries, critic verdicts, profiles and traces are preserved in the subdirectories. The original six-case critic ON/OFF benchmark remains explicitly mock.

Offline/browser checks also exercise a simulated cooldown event; docs/screenshots/cooldown.png shows that UI state and is not a screenshot of an additional live provider run.
