"""Regressions for weaknesses exposed by the multi-dataset release review."""
from pathlib import Path

import pytest

from app.agent_engine import AgentLoop
from app.analytics import resolve_columns
from app.answering import NarrativeAnswer,validate_narrative
from app.config import Settings
from app.data import DatasetStore
from app.llm_schemas import EvidenceItem
from app.question_scope import requested_statistic,unsupported_request
from app.tools import ToolContext,build_default_registry


@pytest.mark.parametrize("question,metric,binary,expected",[
    ("What is total total_amount by region?","total_amount",False,"total"),
    ("How does average total_amount vary?","total_amount",False,"mean"),
    ("How many records have missing resolution_time_hours?","resolution_time_hours",False,"missing_count"),
    ("Which factors relate to resolution_time_hours? Mention missing records.","resolution_time_hours",False,"mean"),
    ("What percentage of subscriptions churned?","is_churned",True,"mean"),
    ("How many subscriptions churned?","is_churned",True,"true_count"),
    ("What is the median score?","score",False,"median"),
])
def test_requested_statistic(question,metric,binary,expected):
    assert requested_statistic(question,metric,binary)==expected


@pytest.mark.parametrize("question",["Forecast next month Conversions","Compare Page Views in July","Calculate an independent effect holding attendance constant","Show only students with score > 80"])
def test_unsupported_scope_is_detected(question):
    assert unsupported_request(question)


@pytest.mark.parametrize("sentence,valid",[
    ("Subject mix fully explains the gap.",False),
    ("There remains no unexplained difference.",False),
    ("The mean was 72.84.",True),
    ("The mean was 72.83.",False),
])
def test_overclaims_and_correct_rounding(sentence,valid):
    fact=EvidenceItem(id="c1",claim="Mean is 72.836. The benchmark is descriptive, not an explanation.",evidence_ids=["s1"])
    draft=NarrativeAnswer.model_validate({"sentences":[{"text":sentence,"finding_ids":["c1"]}]})
    assert bool(validate_narrative(draft,[fact]))==valid


def test_missing_calculated_fact_citation_is_repaired_without_inventing_values():
    facts=[EvidenceItem(id="c1",claim="The means range from 10 to 20.",evidence_ids=["s1"]),
           EvidenceItem(id="c2",claim="The computed difference is 10.5.",evidence_ids=["s2"])]
    draft=NarrativeAnswer.model_validate({"sentences":[{"text":"The computed difference is 10.5 (c1).","finding_ids":["c1"]}]})
    result=validate_narrative(draft,facts)
    assert result[0]["finding_ids"]==["c1","c2"]
    assert result[0]["evidence_ids"]==["s1","s2"] and "(c1)" not in result[0]["text"]
    capped=[facts[0],EvidenceItem(id="c2",claim="Among the displayed groups, the highest mean is 10.5.",evidence_ids=["s2"])]
    unqualified=NarrativeAnswer.model_validate({"sentences":[{"text":"The highest mean is 10.5.","finding_ids":["c1"]}]})
    assert not validate_narrative(unqualified,capped)


def test_rate_difference_units_are_corrected_before_independent_review():
    facts=[EvidenceItem(id="c1",claim="The benchmark gap is 0.346 percentage points, observed gap 25.938 percentage points, residual 25.592 percentage points.",evidence_ids=["s2"])]
    draft=NarrativeAnswer.model_validate({"sentences":[{"text":"The benchmark predicts a 0.35% gap; the observed gap is 25.94%, with a 25.59% arithmetic residual.","finding_ids":["c1"]}]})
    result=validate_narrative(draft,facts)[0]["text"]
    assert "%" not in result and "percentage" in result and "predicts" not in result


def test_outcome_like_grade_label_is_not_ranked_as_an_explanation(tmp_path):
    from app.analytics import computed_claims
    from app.llm_schemas import Observation
    store=DatasetStore();store.load_csv("d",Path("sample_data/student_grades.csv"))
    try:
        context=ToolContext(store,Settings(_env_file=None,sandbox_dir=tmp_path/"sandbox"))
        result=build_default_registry().invoke("bounded_analysis",{"dataset_id":"d","metric":"score","action":"associations","columns":["grade_letter","study_hours_per_week","attendance_percentage","subject"]},context=context)
        assert result.success,result.summary
        assert next(r for r in result.data["rows"] if r["factor"]=="grade_letter")["possible_outcome_label"]
        claims=computed_claims([Observation(step_id="s2",tool="bounded_analysis",parameters={},result_summary=result.summary,data=result.data)])
        assert not any(c.factor=="grade_letter" for c in claims)
        assert result.data["warnings"]
    finally:store.con.close()


async def test_teacher_overlap_is_reported_even_without_model(tmp_path):
    store=DatasetStore();store.load_csv("d",Path("sample_data/student_grades.csv"))
    settings=Settings(_env_file=None,cache_enabled=False,sandbox_dir=tmp_path/"sandbox",trace_dir=tmp_path/"traces")
    try:
        context=ToolContext(store,settings)
        events=[e async for e in AgentLoop(None,build_default_registry(),settings).run("d","Could subjects account for the difference between teachers?",context,selections={"metric":"score","group":"teacher","control":"subject"})]
        report=events[-1]["report"]
        assert report["answer_status"]=="limited" and "cannot separate" in report["answer"]
        mix=report["measurements"][1]
        assert mix["contrast"]["shared_control_levels"]==0
        assert len(mix["warnings"])==2
        assert mix["contrast"]["observed_gap"]==pytest.approx(2.678889,abs=1e-6)
    finally: store.con.close()


async def test_unsupported_forecast_does_not_spend_api_quota(tmp_path):
    store=DatasetStore();store.load_csv("d",Path("sample_data/website_traffic.csv"))
    settings=Settings(_env_file=None,trace_dir=tmp_path/"traces")
    try:
        events=[e async for e in AgentLoop(None,build_default_registry(),settings).run("d","Forecast next month Conversions",ToolContext(store,settings))]
        assert events[-1]["report"]["answer_status"]=="unsupported"
        assert events[-1]["metrics"]["llm_calls"]==0 and events[-1]["metrics"]["tool_calls"]==0
    finally: store.con.close()


def test_boolean_churn_and_ambiguous_outcome(tmp_path):
    store=DatasetStore();store.load_csv("d",Path("sample_data/subscription_churn.csv"))
    try:
        context=ToolContext(store,Settings(_env_file=None))
        profile=context.get_profile("d").to_llm_json()
        scope=resolve_columns(profile,"What percentage of subscriptions have churned?")
        assert scope["metric"]=="is_churned" and not scope["needs_metric_selection"]
        assert resolve_columns(profile,"What is the average success outcome?")["needs_metric_selection"]
    finally:store.con.close()


async def test_totals_get_a_direct_local_answer(tmp_path):
    store=DatasetStore();store.load_csv("d",Path("sample_data/ecommerce_orders.csv"))
    settings=Settings(_env_file=None,cache_enabled=False,sandbox_dir=tmp_path/"sandbox",trace_dir=tmp_path/"traces")
    try:
        events=[e async for e in AgentLoop(None,build_default_registry(),settings).run("d","What is the total total_amount by region?",ToolContext(store,settings))]
        report=events[-1]["report"]
        assert report["analysis_scope"]["statistic"]=="total"
        assert "334,011.09" in report["answer"] and events[-1]["metrics"]["tool_calls"]==1
    finally:store.con.close()
