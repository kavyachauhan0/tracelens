"""Legacy planted-factor experiment; prefer python -m eval.reliability for this workflow.

python -m eval.ablation --provider mock --repeats 2

Real providers require --allow-network. Scores measure exact planted-factor
recovery and false causal conclusions, not full semantic factuality.
"""
import argparse
import asyncio
import csv
from pathlib import Path
import statistics
import uuid

from app.agent_engine import AgentLoop, Planner
from app.config import Settings
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.tools import ToolContext, build_default_registry
from eval.datasets import generate


def score(report, scenario):
    claims = (report or {}).get("supporting_evidence", [])
    explanations = [c for c in claims if c.get("kind") in {"association", "cause"}]
    # Exact structured column and segment match, never an LLM judge/keyword list.
    found = any(c.get("factor") == scenario.cause_column and scenario.cause_value.lower() in c["claim"].lower()
                for c in explanations) if scenario.cause_column else not explanations
    false = sum(c.get("kind") == "cause" and (scenario.cause_column is None or c.get("factor") != scenario.cause_column)
                for c in claims)
    return {"root_cause_found": bool(found), "false_conclusions": false,
            "conclusion_count": len(claims), "causal_claim_count": sum(c.get("kind") == "cause" for c in claims)}


async def run(args):
    if args.provider != "mock" and not args.allow_network:
        raise SystemExit("Real providers consume free-tier quota. Add --allow-network to opt in.")
    if args.repeats < 1 or args.repeats > 5:
        raise SystemExit("Use 1 to 5 repeats to bound free-tier usage.")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    scenarios = generate(output / "datasets")
    rows, runs = [], []
    for enabled in (False, True):
        for scenario in scenarios:
            for repetition in range(args.repeats):
                # Default evaluation is offline even if the developer's .env selects a real provider.
                settings = Settings(_env_file=None if args.provider == "mock" else ".env",
                                    llm_provider=args.provider, critic_enabled=enabled, cache_enabled=False,
                                    trace_dir=output / "traces", sandbox_dir=output / "sandbox")
                store = DatasetStore()
                try:
                    store.load_csv("evaluation", scenario.path)
                    context = ToolContext(store, settings, allowed_dataset_ids=["evaluation"])
                    loop = AgentLoop(Planner(LLMClient(settings)),build_default_registry(),settings)
                    events = [e async for e in loop.run("evaluation",scenario.question,context)]
                    final = events[-1]
                    metrics = final["metrics"]
                    result = {"provider":args.provider,"critic":enabled,"scenario":scenario.name,"repeat":repetition+1,
                              "status":final["status"],**score(final.get("report"),scenario),
                              "steps":metrics["steps"],"tool_errors":metrics["tool_errors"],
                              "tool_error_rate":metrics["tool_errors"]/max(metrics["tool_calls"],1),
                              "llm_calls":metrics["llm_calls"],"investigation_id":final["investigation_id"]}
                    rows.append(result); runs.append({"scenario":scenario.name,"critic":enabled,"events":events})
                    print(f"{args.provider} critic={enabled} {scenario.name} #{repetition+1}: {final['status']}")
                finally:
                    store.con.close()
    with (output / "runs.csv").open("w",newline="",encoding="utf-8") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    summaries=[]
    for enabled in (False,True):
        group=[r for r in rows if r["critic"]==enabled]
        accuracy=[float(r["root_cause_found"]) for r in group]
        false_rates=[r["false_conclusions"]/max(r["conclusion_count"],1) for r in group]
        # Between-repeat variance on the same scenarios, not variance across different scenarios.
        repeat_accuracy=[statistics.mean(float(r["root_cause_found"]) for r in group if r["repeat"]==rep)
                         for rep in range(1,args.repeats+1)]
        summaries.append({"provider":args.provider,"critic":enabled,"runs":len(group),
                          "root_cause_accuracy":statistics.mean(accuracy),
                          "accuracy_stdev_across_repeats":statistics.stdev(repeat_accuracy) if args.repeats>1 else 0,
                          "false_conclusion_rate":statistics.mean(false_rates),
                          "false_conclusions":sum(r["false_conclusions"] for r in group),
                          "causal_claims":sum(r["causal_claim_count"] for r in group),
                          "mean_steps":statistics.mean(r["steps"] for r in group),
                          "tool_error_rate":statistics.mean(r["tool_error_rate"] for r in group),
                          "mean_llm_calls":statistics.mean(r["llm_calls"] for r in group)})
    with (output/"summary.csv").open("w",newline="",encoding="utf-8") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(summaries[0]));writer.writeheader();writer.writerows(summaries)
    lines=["# Critic ablation results","",f"Provider: **{args.provider}**. Repeats per case: {args.repeats}. Seed: 42.","",
           "These are actual runs of the agent against generated CSVs. Mock results test wiring and deterministic policies; they are not real-model reasoning accuracy.","",
           "`root_cause_accuracy` is a limited planted-factor recovery proxy: exact structured factor name plus planted segment in a cited explanation. It does not prove that a temporal contrast or causal mechanism was established. Null cases succeed only with no explanatory claims. `false_conclusion_rate` counts wrong/null **causal** claims per retained claim; it does not detect all unsupported associations or wrong numbers. Always inspect traces and total causal claims (zero causal claims makes this metric trivially zero).","",
           "| Critic | Runs | Factor recovery | Repeat SD | False causal claims / all claims | Causal claims | Mean steps | Tool error rate | Mean provider attempts |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in summaries:
        lines.append(f"| {'ON' if s['critic'] else 'OFF'} | {s['runs']} | {s['root_cause_accuracy']:.1%} | {s['accuracy_stdev_across_repeats']:.3f} | {s['false_conclusion_rate']:.1%} | {s['causal_claims']} | {s['mean_steps']:.2f} | {s['tool_error_rate']:.1%} | {s['mean_llm_calls']:.2f} |")
    lines += ["","No critic benefit should be inferred from an unchanged result. Mock policies are deterministic, so zero repeat variance is expected. A single real-model repeat has unmeasured repeat variance, even though its displayed SD is zero.","","| Case | Planted factor | Difficulty |","|---|---|---|"]
    for scenario in scenarios:
        lines.append(f"| {scenario.name} | {scenario.cause_column or 'none'} | {scenario.note} |")
    lines += ["","Full per-run metrics: `runs.csv`. Exact evidence, queries, critic reviews, token-free provider-attempt counters and reports: `traces/*.json`.","",
              "Run with a real free-tier provider: `python -m eval.ablation --provider groq --allow-network --repeats 1 --output eval/results/groq`. Use your own free API key; do not enable a paid plan. The bounded workflow caps each investigation at three provider attempts. This legacy factor score is not a general accuracy metric."]
    (output/"results.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(f"Wrote {output / 'results.md'}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider",choices=["mock","gemini","groq"],default="mock")
    parser.add_argument("--allow-network",action="store_true")
    parser.add_argument("--repeats",type=int,default=2)
    parser.add_argument("--output",default="eval/results/mock")
    asyncio.run(run(parser.parse_args()))


if __name__=="__main__":
    main()
