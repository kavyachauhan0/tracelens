# Learn and defend Lens in one day

Your main story: **“The model chooses analyses; controlled code computes the results; every reported claim points to evidence; a separate critic can reject it.”** You should be able to draw that on a whiteboard and explain every arrow.

## A realistic study plan

| Time | Read / do | What you should explain afterward |
|---|---|---|
| 45 min | Run a sample, click every tab, download its trace | What the user sees and what an evidence citation means |
| 60 min | `app/data.py`, `app/llm_schemas.py` | How unknown CSV headers/types become a profile and typed contracts |
| 90 min | `app/agent_engine.py`, `app/agent_state.py` | The action → observation loop, revisions, stopping and budgets |
| 45 min | `app/tools.py` | Why registry validation sits between model decisions and execution |
| 60 min | `app/sandbox.py`, `app/sandbox_worker.py` | SQL snapshots, restricted Python, process timeout and limits |
| 45 min | `app/critic.py`, `app/llm_client.py` | Context separation, batching, retries, JSON repair and provider fallback |
| 45 min | `app/main.py`, `app/db.py`, skim `frontend/app.js` | Request → background task → SSE → stored history |
| 60 min | Run tests, read `eval/results/mock/results.md` and one trace | What was actually tested and what the evaluation cannot prove |
| 45 min | Rehearse a 5-minute demo and the questions below | Explain choices and limitations in your own words |

Take breaks. Focus on data flow and invariants; you do not need to memorize CSS or provider SDK signatures.

## Follow one investigation through the code

1. **Upload.** `POST /datasets` checks extension and size, stores the CSV in DuckDB, profiles it, then removes the duplicate uploaded file. The catalog stores the original filename and table mapping so local restarts can restore them.
2. **Question.** `POST /investigations` validates the selected dataset IDs, rejects a second concurrent run, and starts one background investigation. The frontend reads its server-sent event stream using `fetch`, which supports the optional password header.
3. **Setup.** `Planner.map_question` picks relevant real columns. `generate_hypotheses` proposes explanations. This setup is fixed; the subsequent actions are not fixed for real providers.
4. **Decision.** `Planner.decide_next_action` receives the question, profiles, hypotheses, all bounded results and feedback. Pydantic parses a tool call, a revision, or a final decision.
5. **Tool.** The registry validates inputs. A SQL query runs in a private child database containing only selected dataset snapshots. The returned values, success/error, parameters and step ID become an `Observation`.
6. **Replan.** The next prompt includes that observation. A query error does not mean a hypothesis is wrong. A successfully executed query does not mean a hypothesis is right. The model must explicitly revise status and cite successful evidence.
7. **Draft.** On a final decision, the model proposes claims. `grounded_report` removes claims with unknown/failed/empty evidence references, then derives displayed findings and the answer from retained claims. Free-form uncited answer text is not shown.
8. **Critic.** One batch request includes only each claim plus its cited evidence and tool inputs. `reject` removes a claim; `needs_more_evidence` goes back to the loop at most once by default; `accept` retains it. A missing review withholds the claim.
9. **Finish.** The report includes confidence, limitations, unresolved/refuted hypotheses and tool inputs. The loop writes a JSON trace and the API persists events/report to SQLite. If an analysis limit expires first, the answer is explicitly inconclusive, but reserved calls let the reporter and critic preserve supported partial findings. A hard time or exhausted provider limit can still prevent a fresh report; earlier accepted claims survive if available.

The trace contains short action rationales and evidence, not hidden model reasoning. Replaying a trace shows decisions and results; it does not rerun the analyses.

## Four concepts to understand deeply

**Agent loop:** the output of one tool changes the input to the next planning decision. With Gemini/Groq, the model chooses the next action. Demo mode is a small deterministic policy used for structural tests. Do not present demo behavior as model autonomy.

**Structured tools:** the model sends data describing a desired action, never a direct call into your application. Pydantic validates that data. The registry executes the approved function and returns a bounded result or error.

**Grounding:** a claim cites `s1`, which identifies a real analytical result in the trace. This prevents orphaned/unknown citations. It cannot by itself prove that “12.4” was read correctly or that the result establishes causation. The critic reviews that interpretation; you still inspect important conclusions.

**Critic separation:** the critic does not get the investigator's question, hypotheses or conversation. It receives the claim and cited evidence. This reduces dependence on the investigator's narrative, but a model can still share biases with itself or another model. Different-provider/model configuration is available, not proof of independence.

## Read one tiny trace

```json
{
  "step_id": "s1",
  "decision": {
    "type": "tool_call",
    "tool_name": "run_sql",
    "tool_parameters": {
      "dataset_id": "example",
      "query": "SELECT segment, AVG(value) AS mean, COUNT(*) AS n FROM dataset_example GROUP BY segment"
    },
    "reasoning": "Compare the metric across segments."
  },
  "result": {
    "success": true,
    "data": {"rows": [{"segment": "A", "mean": 10.5, "n": 40}]}
  },
  "hypothesis_changes": []
}
```

This is an illustrative snippet, not a measured benchmark result. A report claim citing `s1` must stay within what those values support. “A averaged 10.5 across 40 observations” is descriptive. “A caused the decline” needs a comparison and a suitable causal argument, which this snippet does not supply.

## Choices you should be able to defend

| Choice | Why it fits this project | Tradeoff |
|---|---|---|
| Plain Python loop | Makes control flow visible and easy to test | You implement budgets and recovery yourself |
| DuckDB | SQL and aggregation directly over arbitrary uploaded tables | Shared single-process storage; no automatic semantic schema understanding |
| Pydantic contracts | Invalid model/tool data fails visibly | Valid JSON can still contain a bad analytical interpretation |
| Restricted Python subset | Useful calculations without exposing general filesystem/network APIs | No arbitrary pandas, user functions or normal Python module ecosystem |
| Private SQL snapshots | Other datasets and application metadata are absent from the worker | Snapshot creation adds overhead |
| Independent batch critic | A separate evidence review with few extra calls | Adds latency/quota use and may reject useful claims |
| SSE | Simple one-way progress updates over HTTP | A disconnect does not imply the background investigation stopped |
| One active run | Fits a small free service and bounds API use | Not a multi-user production architecture |
| Build-free frontend | Easy deployment and readable UI state | Less component structure than a larger framework app |
| Render free service | One deployment for UI, Python, stream and storage | Cold starts and temporary storage |

## Likely interview questions

**“Why is this more than an LLM wrapper?”**

The model selects structured actions based on real tool observations, repairs queries from errors, explicitly revises hypotheses, and sends cited claims to a separate reviewer. Computation comes from DuckDB/statistics, not generated numbers. Show a trace to substantiate that answer.

**“Is it a multi-agent system?”**

It has two narrowly defined model roles: investigator and independent batch critic. The investigator drives a bounded loop. The critic evaluates cited claims in a separate request. There is no swarm or parallel agent scheduler. Clear responsibilities matter more than agent count.

**“How do you prevent hallucinations?”**

You constrain output shapes, compute evidence with tools, discard invalid citations, withhold unaccepted critic claims, and stop inconclusively on budget exhaustion. These reduce failure modes; they do not eliminate hallucinations or prove causality. Show the limits as well as the safeguards.

**“Can users run arbitrary Python?”**

No. It is an allowlisted subset with immutable input, no general object attributes or filesystem/network functions, and a subprocess deadline. Linux also applies CPU/address-space limits. Windows lacks the same OS memory limits. It is not a production hostile-code sandbox; widening the language would require a stronger execution service.

**“What does ‘supported’ mean?”**

The investigator explicitly judged a hypothesis supportive of cited results. It does not mean a tool merely executed, or that a p-value crossed a threshold, or that a causal effect was proven. Hypothesis confidence values are display/state categories, not Bayesian posteriors or calibrated probabilities.

**“Did the critic improve accuracy?”**

The checked-in mock ablation showed no improvement: 33.3% factor recovery both ON and OFF, with one extra batch call when ON. Mock is deterministic and not a reasoning model. One simple live Gemini comparison passed after a schema adapter fix; a real-provider quality ablation is still needed before making a performance claim. A good result is a truthful measured result, including a negative one.

**“Why isn't the evaluation score enough?”**

Exact factor/segment matching can reward a shallow association without a causal explanation. The false-conclusion metric only catches wrong causal-factor claims, missing some wrong numbers and confounded associations. The tiny synthetic suite also differs from messy real data. Explain those limitations and inspect traces.

**“What would you improve next?”**

First run real-model ablations and inspect failures. Then improve the deterministic scoring for numeric contradictions and conditional/time comparisons. For actual multi-user use, add per-user storage/authorization and a durable worker queue. Those are future requirements, not necessary additions to this portfolio version.

## A defensible resume bullet

“Built an autonomous CSV investigation agent with dynamic SQL/Python tool use, evidence-linked reports, an independent claim critic, live execution traces, and a reproducible critic ablation harness using FastAPI and DuckDB.”

Add measured latency/accuracy improvements only after running genuine provider experiments. If asked about AI-assisted development, explain the assistance honestly and demonstrate that you can modify and defend the implementation.


## Explain the free-tier design

The providers impose token-per-minute and daily allowances. A temporary per-minute error is a scheduling constraint: the client reads the reset timing, emits a visible cooldown event, waits asynchronously and retries within a bounded overall timeout. A daily allowance cannot be restored by a short retry, and a single oversized request cannot be made to fit simply by waiting.

We reduce avoidable prompt size rather than hide evidence: schemas lose repetitive metadata, queries appear once in state, SQL table keys are transmitted once as columns, and repeated critic citations share one evidence map. All actual analytical rows/values remain available to the model, and the full result is kept in the trace. A smaller report schema and bounded output reduce generated tokens. Free-tier settings favor four focused analyses and preserve calls for the report/critic; they do not guarantee that every explanatory question can be resolved.

The real Groq descriptive check completed with five accepted findings after one cooldown. The order-mix explanation remained partial despite accepted descriptive numbers. Use that distinction in an interview: successful integration and faithful reporting are different from causal accuracy.
