"""Exact screenshot questions, independent CSV checks and adversarial AI reviews."""
import csv
import json
from pathlib import Path
import pytest
from app.agent_engine import AgentLoop, Planner
from app.answering import calculation_issues
from app.config import Settings
from app.critic import Critic
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.llm_providers import LLMProvider
from app.tools import ToolContext, build_default_registry
from eval.release_review import verify

from eval.screenshot_cases import CASES

class RejectEverything(LLMProvider):
    name="groq"
    def __init__(self): self.calls=[]
    async def complete_json(self,**kwargs):
        self.calls.append(kwargs["schema_name"])
        if kwargs["schema_name"]=="AnalysisChoice": return json.dumps({"action":"finish","reason":"Baseline enough"})
        assert kwargs["schema_name"]=="CriticResponse"
        from app.llm_providers import _find_first_json_object
        batch=_find_first_json_object(kwargs["user_prompt"],required_key="claims")
        return json.dumps({"reviews":[{"claim_id":x["claim"]["id"],"verdict":"needs_more_evidence","reason":"Only the overall total is provided."} for x in batch["claims"]]})

async def investigate(case,tmp_path,provider=None):
    settings=Settings(_env_file=None,llm_provider="groq" if provider else "mock",groq_api_key="unused",cache_enabled=False,trace_dir=tmp_path/"traces",sandbox_dir=tmp_path/"sandbox")
    store=DatasetStore();store.load_csv("d",Path("sample_data")/f"{case['dataset']}.csv")
    try:
        planner=critic=None
        if provider:
            client=LLMClient(settings,primary=provider);planner=Planner(client)
            critic=Critic(LLMClient(settings,primary=provider,metrics=client.metrics))
        events=[e async for e in AgentLoop(planner,build_default_registry(),settings,critic=critic).run("d",case["question"],ToolContext(store,settings),selections=case.get("selections"))]
        return events[-1]
    finally:store.con.close()

@pytest.mark.parametrize("case",CASES,ids=lambda c:c["id"])
async def test_exact_screenshot_answers_against_independent_csv(case,tmp_path):
    final=await investigate(case,tmp_path);report=final["report"]
    with (Path("sample_data")/f"{case['dataset']}.csv").open(encoding="utf-8") as f:raw=list(csv.DictReader(f))
    assert not verify(case,report,raw)
    for expected in case["required"]:assert expected in report["answer"],report["answer"]
    assert final["metrics"]["llm_calls"]==0
    if not case.get("status"): assert report["calculation_validation"]["status"]=="passed"
    if not case.get("status"):
        for jargon in ["Pearson", "quartile", "arithmetic residual", "unadjusted", "non-finite", "circular"]:
            assert jargon not in report["answer"],report["answer"]
        assert report["answer_details"]


@pytest.mark.parametrize("case",CASES[:-1],ids=lambda c:c["id"])
async def test_wrong_critic_cannot_delete_or_change_calculated_answers(case,tmp_path):
    local=await investigate(case,tmp_path/"local")
    provider=RejectEverything();ai=await investigate(case,tmp_path/"ai",provider)
    assert ai["report"]["answer"]==local["report"]["answer"]
    assert ai["report"]["answer_sentences"]==local["report"]["answer_sentences"]
    assert ai["report"]["answer_source"]=="computed"
    assert ai["report"]["ai_status"]=="reviewed"
    assert "advisory" in ai["report"]["ai_note"]
    assert 1<=len(provider.calls)<=2 and "NarrativeAnswer" not in provider.calls

async def test_named_factors_limit_investigation_to_requested_columns(tmp_path):
    report=(await investigate(CASES[1],tmp_path))["report"]
    assert {r["factor"] for r in report["measurements"][1]["rows"]}=={"study_hours_per_week","attendance_percentage"}
    assert "grade_letter" not in report["answer"]

async def test_runtime_arithmetic_check_detects_tampered_values(tmp_path):
    report=(await investigate(CASES[0],tmp_path))["report"]
    data=report["measurements"][0]
    assert calculation_issues(data)==[]
    data["rows"][0]["mean"]=9999
    assert "mean/total mismatch" in calculation_issues(data)
    assert calculation_issues({"operation":"overview","rows":[{}]})


async def test_inconsistent_tool_output_is_withheld(tmp_path):
    from app.tools import ToolResult
    class BrokenRegistry:
        def invoke(self,*args,**kwargs):
            return ToolResult(tool_name="bounded_analysis",success=True,summary="bad",data={"operation":"overview","rows":[{}]})
    settings=Settings(_env_file=None,cache_enabled=False,trace_dir=tmp_path/"traces")
    store=DatasetStore();store.load_csv("d",Path("sample_data/student_grades.csv"))
    try:
        events=[e async for e in AgentLoop(None,BrokenRegistry(),settings).run("d","What is the average score?",ToolContext(store,settings))]
        final=events[-1]
        assert final["metrics"]["tool_errors"]==1
        assert final["report"]["measurements"]==[] and final["report"]["answer_sentences"]==[]
        assert final["report"]["calculation_validation"]["status"]=="no_results"
    finally:store.con.close()


async def test_binary_association_rates_and_gaps_have_distinct_units(tmp_path):
    path=tmp_path/"rates.csv"
    path.write_text("plan,is_churned\n"+"a,true\n"*8+"b,false\n"*8,encoding="utf-8")
    store=DatasetStore();store.load_csv("d",path)
    settings=Settings(_env_file=None,cache_enabled=False,trace_dir=tmp_path/"traces")
    try:
        events=[e async for e in AgentLoop(None,build_default_registry(),settings).run("d","How is plan associated with is_churned?",ToolContext(store,settings))]
        report=events[-1]["report"]
        assert "100%" in report["answer"] and "0%" in report["answer"] and "100 percentage points" in report["answer"]
        assert any("100 percentage points" in c["claim"] for c in report["supporting_evidence"])
    finally:store.con.close()


async def test_all_five_requested_factors_can_have_cited_answers(tmp_path):
    path=tmp_path/"five.csv"
    path.write_text("score,alpha,beta,gamma,delta,epsilon\n"+"".join(f"{i+.1},{i+.2},{i*2+.3},{i*3+.4},{i*4+.5},{i*5+.6}\n" for i in range(20)),encoding="utf-8")
    store=DatasetStore();store.load_csv("d",path)
    settings=Settings(_env_file=None,cache_enabled=False,trace_dir=tmp_path/"traces")
    try:
        question="How are alpha, beta, gamma, delta and epsilon associated with score?"
        events=[e async for e in AgentLoop(None,build_default_registry(),settings).run("d",question,ToolContext(store,settings))]
        report=events[-1]["report"]
        for factor in ["alpha","beta","gamma","delta","epsilon"]:
            assert factor in report["answer"].lower()
        assert len(report["supporting_evidence"])==5
    finally:store.con.close()


async def test_no_eligible_factors_declines_instead_of_substituting_a_mean(tmp_path):
    path=tmp_path/"identifiers.csv"
    path.write_text("score,row_id\n"+"".join(f"{i+.5},{i}\n" for i in range(20)),encoding="utf-8")
    store=DatasetStore();store.load_csv("d",path)
    settings=Settings(_env_file=None,cache_enabled=False,trace_dir=tmp_path/"traces")
    try:
        events=[e async for e in AgentLoop(None,build_default_registry(),settings).run("d","Which factors are associated with score?",ToolContext(store,settings))]
        final=events[-1]
        assert final["report"]["answer_status"]=="unsupported"
        assert "eligible factor" in final["report"]["answer"]
        assert final["metrics"]["llm_calls"]==0 and final["metrics"]["tool_calls"]==0
    finally:store.con.close()


async def test_plain_answer_keeps_exact_methods_and_sample_sizes_in_details(tmp_path):
    report=(await investigate(CASES[1],tmp_path))["report"]
    detailed=" ".join(s["text"] for s in report["answer_details"])
    assert "72.84" in report["answer"] and "66.47" in report["answer"]
    for value in ["72.836","66.474","125","115","0.33","0.059","tied"]:
        assert value in detailed
    assert "doesn't prove" in report["answer"]
    assert all(s["finding_ids"] and s["evidence_ids"] for s in report["answer_details"])


def test_simple_display_preserves_tiny_values_and_does_not_show_negative_zero():
    from app.answering import short_number
    assert short_number(0.0001)=="less than 0.01"
    assert short_number(-0.0001)=="between -0.01 and 0"
    assert short_number(-0.0)=="0"


@pytest.mark.parametrize("question,expected",[
    ("What is the average score?",False),
    ("How many tickets are missing resolution time?",False),
    ("What percentage of subscriptions have churned?",False),
    ("Why do scores differ?",True),
    ("Compare study hours and attendance and explain the limits.",True),
    ("How was the average score calculated?",True),
    ("What does the churn rate mean?",True),
    ("Could subject mix account for the difference?",True),
])
def test_explanation_depth_follows_the_question(question,expected):
    from app.answering import wants_explanation
    assert wants_explanation(question) is expected


async def test_simple_lookup_stays_brief_but_calculation_question_gets_a_method(tmp_path):
    simple=dict(CASES[0],question="What is the average score?")
    detailed=dict(simple,question="What is the average score? How was this calculated?")
    short=(await investigate(simple,tmp_path/"short"))["report"]
    expanded=(await investigate(detailed,tmp_path/"expanded"))["report"]
    assert len(short["answer_sentences"])==1
    assert not any(s.get("role")=="explanation" for s in short["answer_sentences"])
    explanation=[s for s in expanded["answer_sentences"] if s.get("role")=="explanation"]
    assert explanation and "divided by 450" in explanation[0]["text"]
    assert short["measurements"]==expanded["measurements"]
    assert "69.42" in short["answer"] and "69.42" in expanded["answer"]


async def test_factor_explanation_defines_groups_and_avoids_claiming_separate_effects(tmp_path):
    report=(await investigate(CASES[1],tmp_path))["report"]
    explanation=" ".join(s["text"] for s in report["answer_sentences"] if s.get("role")=="explanation")
    assert "top quarter" in explanation and "same value" in explanation
    assert "study hours per week had a clearer link" in explanation
    assert "does not show which factor has a separate effect" in explanation
    assert "Each factor was checked on its own" in explanation
    assert all(s["finding_ids"] and s["evidence_ids"] for s in report["answer_sentences"])


async def test_teacher_explanation_makes_unfair_comparison_clear(tmp_path):
    report=(await investigate(CASES[2],tmp_path))["report"]
    explanation=" ".join(s["text"] for s in report["answer_sentences"] if s.get("role")=="explanation")
    assert "share some subjects" in explanation and "tangled together" in explanation
    assert report["answer_status"]=="limited"
    assert "no subjects in common" in report["answer"]
