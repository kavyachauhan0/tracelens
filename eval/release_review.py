"""Question/answer release checks. Default offline; --live explicitly uses API quota."""
import argparse
import asyncio
import csv
import json
import math
from pathlib import Path
import statistics
import time

from app.agent_engine import AgentLoop, Planner
from app.bounded_workflow import bounded_settings
from app.config import Settings
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.tools import ToolContext, build_default_registry


# Expectations are declared independently of the model's selected scope.
CASES = [
    dict(id="student_mean",dataset="student_grades",level="easy",question="What is the average score?",metric="score",stat="mean"),
    dict(id="student_factors",dataset="student_grades",level="medium",question="What is associated with higher student scores? Compare study hours and attendance, without claiming causation.",metric="score",stat="mean",live=True),
    dict(id="teacher_overlap",dataset="student_grades",level="hard",question="Why do average scores differ between teachers? Could subject mix explain the gap? Explain what this cannot establish about teacher effectiveness.",metric="score",stat="mean",selections={"metric":"score","group":"teacher","control":"subject"},live=True),
    dict(id="order_total",dataset="ecommerce_orders",level="easy",question="What is the total total_amount by region?",metric="total_amount",stat="total",live=True),
    dict(id="order_mix",dataset="ecommerce_orders",level="hard",question="How does average total_amount vary by region, and how does the product category mix benchmark compare with the observed gap?",metric="total_amount",stat="mean",selections={"metric":"total_amount","group":"region","control":"product_category"},live=True),
    dict(id="support_missing",dataset="support_tickets",level="easy",question="How many tickets have missing resolution_time_hours?",metric="resolution_time_hours",stat="missing_count",live=True),
    dict(id="support_priority",dataset="support_tickets",level="medium",question="How does average resolution_time_hours differ by priority?",metric="resolution_time_hours",stat="mean"),
    dict(id="support_factors",dataset="support_tickets",level="hard",question="Which factors are associated with longer resolution_time_hours? Distinguish association from causation and mention missing records.",metric="resolution_time_hours",stat="mean",live=True),
    dict(id="churn_rate",dataset="subscription_churn",level="easy",question="What percentage of subscriptions have churned?",metric="is_churned",stat="mean",live=True),
    dict(id="churn_count",dataset="subscription_churn",level="easy",question="How many subscriptions have churned?",metric="is_churned",stat="true_count"),
    dict(id="churn_mix",dataset="subscription_churn",level="hard",question="How does churn rate vary by country, and how does the plan mix benchmark compare with that gap?",metric="is_churned",stat="mean",selections={"metric":"is_churned","group":"user_country","control":"plan_type"},live=True),
    dict(id="traffic_sources",dataset="website_traffic",level="medium",question="Which Traffic Source has the highest average Conversions?",metric="Conversions",stat="mean",live=True),
    dict(id="forecast_limit",dataset="website_traffic",level="unsupported",question="Predict next month Conversions.",status="unsupported"),
    dict(id="date_filter_limit",dataset="website_traffic",level="unsupported",question="What were total Page Views in July?",status="unsupported"),
    dict(id="ambiguous_measure",dataset="student_grades",level="ambiguous",question="What is the average success outcome?",status="needs_selection"),
]


def numeric(raw, binary=False):
    if raw in {"",None}:
        return None
    try:
        value = (100.0 if str(raw).lower()=="true" else 0.0) if binary else (1.0 if str(raw).lower()=="true" else 0.0) if str(raw).lower() in {"true","false"} else float(raw)
        return value if math.isfinite(value) else None
    except (ValueError,TypeError):
        return None


def verify(case, report, raw):
    failures=[]
    def check(ok, message):
        if not ok: failures.append(message)
    def equal(actual,expected,message):
        check(actual is None and expected is None or actual is not None and expected is not None and math.isclose(actual,expected,rel_tol=1e-9,abs_tol=1e-8),message)
    if case.get("status"):
        check(report["answer_status"]==case["status"],"incorrect unsupported/clarification response")
        return failures
    scope=report["analysis_scope"]
    check(scope["metric"]==case["metric"],"wrong outcome selected")
    check(scope["statistic"]==case["stat"],"wrong statistic selected")
    for measurement in report["measurements"]:
        metric=measurement.get("metric",scope["metric"])
        binary=measurement.get("binary_outcome",False)
        operation=measurement["operation"]
        if operation=="overview":
            for row in measurement["rows"]:
                group=measurement.get("group")
                subset=raw if row["overall"] else [r for r in raw if str(r[group]).casefold()==str(row["segment"]).casefold() or not r[group] and row["segment"] is None]
                vals=[v for r in subset if (v:=numeric(r[metric],binary)) is not None]
                equal(row["rows"],len(subset),"wrong row count")
                equal(row["valid"],len(vals),"wrong finite count")
                equal(row["mean"],statistics.mean(vals) if vals else None,"wrong mean")
                equal(row["total"],sum(vals) if vals else None,"wrong total")
                equal(row["median"],statistics.median(vals) if vals else None,"wrong median")
                equal(row["minimum"],min(vals) if vals else None,"wrong minimum")
                equal(row["maximum"],max(vals) if vals else None,"wrong maximum")
                equal(row["missing_percent"],100*sum(not r[metric] for r in subset)/len(subset),"wrong missing percentage")
                if row.get("share_of_total_percent") is not None:
                    total=sum(numeric(r[metric],binary) or 0 for r in raw)
                    equal(row["share_of_total_percent"],100*sum(vals)/total,"wrong share of total")
                equal(row["missing_count"],sum(not r[metric] for r in subset),"wrong missing count")
                if binary: equal(row["true_count"],sum(v==100 for v in vals),"wrong positive-outcome count")
        elif operation=="mix":
            g,c=measurement["group"],measurement["control"]
            clean=[r for r in raw if r[g] and r[c] and numeric(r[metric],binary) is not None]
            pooled={key:statistics.mean(numeric(r[metric],binary) for r in clean if r[c]==key) for key in {r[c] for r in clean}}
            for row in measurement["rows"]:
                subset=[r for r in clean if r[g]==row["segment"]]
                equal(row["actual_mean"],statistics.mean(numeric(r[metric],binary) for r in subset),"wrong mix actual mean")
                equal(row["mix_expected_mean"],statistics.mean(pooled[r[c]] for r in subset),"wrong pooled benchmark")
            if case["id"]=="teacher_overlap":
                check(measurement["contrast"]["shared_control_levels"]==0 and bool(measurement["warnings"]),"missing overlap/circularity warning")
                import re
                check(bool(re.search(r"cannot (?:be )?(separate[ds]?|distinguish)|confounded|can't distinguish|no shared|no subjects in common",report["answer"],re.I)),"answer omits identifiability limitation")
            if case["id"] in {"order_mix","churn_mix"}:
                check("benchmark" in report["answer"].lower() or "composition" in report["answer"].lower() or "comparison using" in report["answer"].lower(),"answer ignores requested composition comparison")
        elif operation=="associations":
            for row in measurement["rows"]:
                factor=row["factor"]
                if row["factor_type"]!="numeric":
                    groups={}
                    for r in raw:
                        value=numeric(r[metric],binary)
                        if r[factor] and value is not None:
                            groups.setdefault(r[factor],[]).append(value)
                    groups={g:values for g,values in groups.items() if len(values)>=5}
                    if groups:
                        equal(row["lower_mean"],min(statistics.mean(v) for v in groups.values()),"wrong categorical minimum mean")
                        equal(row["upper_mean"],max(statistics.mean(v) for v in groups.values()),"wrong categorical maximum mean")
                        equal(row["lower_n"],len(groups[row["lower_group"]]),"wrong categorical low-group count")
                        equal(row["upper_n"],len(groups[row["upper_group"]]),"wrong categorical high-group count")
                    continue
                pairs=[(numeric(r[factor]),numeric(r[metric],binary)) for r in raw if numeric(r[factor]) is not None and numeric(r[metric],binary) is not None]
                if len(pairs)<2: continue
                x,y=zip(*pairs)
                corr=statistics.correlation(x,y) if len(set(x))>1 and len(set(y))>1 else None
                equal(row["correlation"],corr,"wrong correlation")
                q1,_,q3=statistics.quantiles(x,n=4,method="inclusive")
                equal(row["lower_mean"],statistics.mean(v for a,v in pairs if a<=q1),"wrong lower-quartile mean")
                equal(row["upper_mean"],statistics.mean(v for a,v in pairs if a>=q3),"wrong upper-quartile mean")
    check(bool(report["answer_sentences"]),"no supported answer sentences")
    facts={f["id"] for f in report["supporting_evidence"]}
    evidence={m["step_id"] for m in report["measurements"]}
    for sentence in [*report["answer_sentences"],*report.get("answer_details",[])]:
        check(bool(sentence["finding_ids"]) and set(sentence["finding_ids"]).issubset(facts),"answer has unknown finding references")
        check(bool(sentence["evidence_ids"]) and set(sentence["evidence_ids"]).issubset(evidence),"answer has unknown analytical evidence")
    return failures


async def main(cases=CASES, destination="release-audit", verifier=verify):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--case",action="append",default=[])
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--rerun",action="store_true")
    args=parser.parse_args()
    output=Path("data/evaluations")/destination/("live" if args.live else "offline")
    output.mkdir(parents=True,exist_ok=True)
    cases=[c for c in cases if (not args.case or c["id"] in args.case) and (not args.live or c.get("live"))]
    result_path=output/"results.json"
    results=json.loads(result_path.read_text(encoding="utf-8")) if args.resume and result_path.exists() else []
    cases=[c for c in cases if args.rerun or not any(r["case"]==c["id"] and r["passed"] for r in results)]
    recent=[]
    if args.live and results:
        # A resumed process honours usage from the prior process's last window.
        age=time.time()-result_path.stat().st_mtime
        recent=[(time.monotonic()-age, sum(r["metrics"].get(k,0) for r in results[-2:] for k in ("input_tokens","output_tokens")))]
    for case in cases:
        if args.live:
            # Stay within a conservative shared TPM budget; do not rotate keys or retry storms.
            while sum(tokens for t,tokens in recent if time.monotonic()-t<65)>2500:
                delay=min(30,max(1,65-(time.monotonic()-recent[0][0])))
                print(f"Waiting {delay:.0f}s for the free token window",flush=True)
                await asyncio.sleep(delay)
                recent=[(t,n) for t,n in recent if time.monotonic()-t<65]
        settings=Settings(_env_file=".env" if args.live else None,cache_enabled=False,
            trace_dir=output/"traces",sandbox_dir=output/"sandbox")
        store=DatasetStore(); path=Path("sample_data")/f"{case['dataset']}.csv"
        try:
            store.load_csv("release_"+case["id"],path)
            planner=Planner(LLMClient(bounded_settings(settings))) if args.live else None
            started=time.monotonic()
            events=[e async for e in AgentLoop(planner,build_default_registry(),settings).run("release_"+case["id"],case["question"],ToolContext(store,settings),selections=case.get("selections"))]
            final=events[-1]; report=final["report"]
            with path.open(encoding="utf-8") as f: raw=list(csv.DictReader(f))
            failures=verifier(case,report,raw)
            if args.live and not case.get("status") and report["ai_status"]!="reviewed": failures.append("live AI review unavailable; local result only")
            if final["metrics"]["tool_errors"]: failures.append("tool error")
            item={"case":case["id"],"dataset":case["dataset"],"level":case["level"],"question":case["question"],"passed":not failures,"failures":failures,
                  "answer":report["answer"],"answer_status":report["answer_status"],"ai_status":report["ai_status"],"metrics":final["metrics"],"seconds":round(time.monotonic()-started,2),"investigation_id":final["investigation_id"]}
            results=[r for r in results if r["case"]!=case["id"]]+[item]
            (output/"results.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
            tokens=final["metrics"].get("input_tokens",0)+final["metrics"].get("output_tokens",0)
            recent.append((time.monotonic(),tokens))
            print(json.dumps(item),flush=True)
        finally:
            store.con.close()
    print(json.dumps({"mode":"live" if args.live else "offline","passed":sum(r["passed"] for r in results),"cases":len(results),"api_calls":sum(r["metrics"]["llm_calls"] for r in results)}),flush=True)
    if any(not r["passed"] for r in results): raise SystemExit(1)


if __name__=="__main__":
    asyncio.run(main())
