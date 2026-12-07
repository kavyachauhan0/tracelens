"""Offline tests for the agent boundary, evidence/critic contract and limits."""
import json

import pytest

from app.agent_engine import AgentLoop, Planner, grounded_report
from app.agent_state import InvestigationState
from app.config import Settings
from app.critic import Critic
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.llm_providers import LLMProvider, MockLLMProvider
from app.llm_schemas import EvidenceItem, FinalReport, Observation
from app.tools import ToolContext, build_default_registry


@pytest.fixture
def context(tmp_path):
    source = tmp_path / "odd.csv"
    source.write_text("segment,metric\na,10.5\na,20.5\nb,3.5\nb,4.5\n", encoding="utf-8")
    store = DatasetStore()
    store.load_csv("odd", source)
    settings = Settings(_env_file=None, llm_provider="mock", trace_dir=tmp_path / "traces",
                        sandbox_dir=tmp_path / "sandbox", plot_dir=tmp_path / "plots")
    return ToolContext(store=store, settings=settings, allowed_dataset_ids=["odd"])


def invoke(context, name, **params):
    return build_default_registry().invoke(name, {"dataset_id": "odd", **params}, context=context)


def test_python_calculates_real_values(context):
    result = invoke(context, "run_python", code="import statistics\nresult = {'mean': statistics.mean(data['metric']), 'n': len(data['metric'])}")
    assert result.success, result.summary
    assert result.data["result"] == {"mean": 9.75, "n": 4}


@pytest.mark.parametrize("code", [
    "import os\nresult = 1", "import socket\nresult = 1", "import pathlib\nresult = 1",
    "result = open('.env').read()", "result = data.__class__", "result = eval('1')",
    "data['metric'] = (0,)\nresult = 1", "data = {}\nresult = 1",
    "import math\nmath = 1\nresult = 1", "result = [x for data in [1]]",
    "result = ().__class__.__base__.__subclasses__()", "while True: pass",
    "result = [x for x in (1,2)].pop()",
])
def test_python_rejects_unsafe_syntax(context, code):
    result = invoke(context, "run_python", code=code)
    assert not result.success
    assert context.store.con.execute('SELECT SUM(metric) FROM dataset_odd').fetchone()[0] == 39


def test_python_wall_timeout(context):
    context.settings.tool_timeout_seconds = .15
    result = invoke(context, "run_python", code="result = sum(x*y for x in range(50000) for y in range(50000))")
    assert not result.success and "timed out" in result.summary


@pytest.mark.parametrize("code", ["result = 'a' * (1000000 * 1000000)",
                                  "result = list(range(1000000))",
                                  "result = [x for x in range(50000) for y in range(2)]"])
def test_python_bounds_allocated_collections(context, code):
    result = invoke(context, "run_python", code=code)
    assert not result.success and ("exceeds" in result.summary or "limit" in result.summary)


def test_python_output_cap_and_sampling(context):
    context.settings.max_tool_output_bytes = 256
    result = invoke(context, "run_python", code="result = list(range(10000))")
    assert not result.success and "limit" in result.summary
    context.settings.max_tool_output_bytes = 24000
    context.settings.max_python_rows = 2
    result = invoke(context, "run_python", code="result = len(data['metric'])")
    assert result.success and result.truncated and result.data["total_rows"] == 4


def test_sql_output_row_cap_and_external_access(context):
    context.settings.max_sql_result_rows = 2
    result = invoke(context, "run_sql", query="SELECT * FROM dataset_odd")
    assert result.success and result.truncated and len(result.data["rows"]) == 2
    result = invoke(context, "run_sql", query="SELECT * FROM parquet_scan('secret.parquet')")
    assert not result.success
    result = invoke(context, "run_sql", query="SELECT * FROM _dataset_catalog")
    assert not result.success


def test_sql_timeout_and_no_write(context):
    context.settings.tool_timeout_seconds = .3
    result = invoke(context, "run_sql", query="SELECT SUM(a.i * b.i) FROM range(1000000) a(i), range(1000000) b(i)")
    assert not result.success and "timed out" in result.summary
    result = invoke(context, "run_sql", query="DELETE FROM dataset_odd")
    assert not result.success


def test_dataset_scope_and_multi_csv_join(context, tmp_path):
    path = tmp_path / "second.csv"
    path.write_text("segment,label\na,one\nb,two\n", encoding="utf-8")
    context.store.load_csv("second", path)
    result = invoke(context, "run_sql", query="SELECT * FROM dataset_second")
    assert not result.success
    context.allowed_dataset_ids.append("second")
    result = invoke(context, "run_sql", query="SELECT label, AVG(metric) AS mean FROM dataset_odd JOIN dataset_second USING(segment) GROUP BY label")
    assert result.success and len(result.data["rows"]) == 2


def test_catalog_survives_restart(tmp_path):
    path = tmp_path / "warehouse.duckdb"
    source = tmp_path / "source.csv"
    source.write_text("a,b\nx,1.5\ny,2.5\n", encoding="utf-8")
    store = DatasetStore(str(path))
    store.load_csv("persist", source, source_filename="original.csv")
    store.con.close()
    restored = DatasetStore(str(path))
    assert restored.source_filename_for("persist") == "original.csv"
    assert restored.table_for("persist") == "dataset_persist"
    restored.con.close()


def test_citations_filter_unknown_failed_empty_and_free_text():
    state = InvestigationState(investigation_id="i",dataset_id="d",question="why")
    state.observations = [Observation(step_id="s1",tool="run_sql",parameters={},result_summary="ok",data={"rows":[{"n":4}]}),
                          Observation(step_id="s2",tool="run_sql",parameters={},result_summary="error",success=False),
                          Observation(step_id="s3",tool="run_sql",parameters={},result_summary="empty",data={"rows":[]})]
    report = FinalReport(question="why",answer="invented",confirmed_findings=["invented"],supporting_evidence=[
        EvidenceItem(claim="There are four rows.",evidence_ids=["s1"]),
        EvidenceItem(claim="invented",evidence_ids=["s999"]), EvidenceItem(claim="failed",evidence_ids=["s2"]),
        EvidenceItem(claim="empty",evidence_ids=["s3"]),EvidenceItem(claim="uncited"),
    ])
    result = grounded_report(report,state)
    assert result.confirmed_findings == ["There are four rows."]
    assert "invented" not in result.answer


class ScriptProvider(LLMProvider):
    name = "mock"

    def __init__(self, *, critic_verdicts=None, bad_sql=False, revise=False):
        self.inputs, self.actions = [], 0
        self.critic_verdicts = list(critic_verdicts or ["accept"])
        self.bad_sql, self.revise = bad_sql, revise

    async def complete_json(self, *, system_prompt, user_prompt, json_schema, schema_name):
        self.inputs.append((schema_name,system_prompt,user_prompt))
        if schema_name == "QuestionMapping":
            result = {"target_metric_column":"metric"}
        elif schema_name == "HypothesesResponse":
            result = {"hypotheses":[{"description":"Check the metric"}]}
        elif schema_name == "AgentDecision":
            self.actions += 1
            if self.actions == 1 or (self.bad_sql and self.actions == 2) or ('"needs_more_evidence"' in user_prompt and self.actions == 3):
                query = "SELECT missing FROM dataset_odd" if self.bad_sql and self.actions == 1 else f"SELECT AVG(metric) AS mean, COUNT(*) AS n FROM dataset_odd WHERE metric > {-self.actions}"
                result = {"decision":{"type":"tool_call","tool_name":"run_sql","tool_parameters":{"dataset_id":"odd","query":query}}}
            elif self.revise and self.actions == 2:
                result = {"decision":{"type":"revise","reasoning":"Results measured", "revisions":[{
                    "hypothesis_id":"h1","status":"supported","evidence_ids":["s1"],"reason":"Mean and sample measured."}]}}
            else:
                result = {"decision":{"type":"final","reasoning":"Sufficient descriptive evidence"}}
        elif schema_name == "FinalReport":
            step = "s2" if self.bad_sql else "s1"
            result = {"question":"why", "supporting_evidence":[{"claim":"The mean is 9.75 (n=4).","evidence_ids":[step]}]}
        elif schema_name == "CriticResponse":
            verdict = self.critic_verdicts.pop(0) if len(self.critic_verdicts)>1 else self.critic_verdicts[0]
            result = {"reviews":[{"claim_id":"c1","verdict":verdict,"reason":"Test review","requested_analysis":"Check sample coverage"}]}
        else:
            raise AssertionError(schema_name)
        return json.dumps(result)


async def run_script(context, provider, **overrides):
    settings = context.settings.model_copy(update=overrides)
    llm = LLMClient(settings,primary=provider)
    critic = Critic(LLMClient(settings,primary=provider,metrics=llm.metrics))
    loop = AgentLoop(Planner(llm),build_default_registry(),settings,critic=critic)
    return [e async for e in loop.run("odd","Private investigation question",context)]


async def test_error_recovery_and_full_values_in_context(context):
    provider = ScriptProvider(bad_sql=True)
    events = await run_script(context,provider)
    assert [e["success"] for e in events if e["event"]=="TOOL_RESULT"] == [False,True]
    report_prompts = [p for name,_,p in provider.inputs if name=="FinalReport"]
    assert '9.75' in report_prompts[0] and 'missing' in report_prompts[0]
    assert events[-1]["report"]["confirmed_findings"]


async def test_budget_trace_and_hypothesis_revision(context):
    events = await run_script(context,ScriptProvider(revise=True))
    assert events[-1]["status"] == "finished"
    trace = json.loads(next(context.settings.trace_dir.glob("*.json")).read_text(encoding="utf-8"))
    assert trace["version"] == 1 and trace["hypotheses"][0]["status"] == "supported"
    assert any(s["hypothesis_changes"] for s in trace["steps"])
    assert all({"step_id","decision","result","hypothesis_changes"} <= s.keys() for s in trace["steps"])
    events = await run_script(context,ScriptProvider(),max_iterations=1)
    assert events[-1]["status"] == "budget_exceeded"
    assert events[-1]["report"]["conclusion"] == "inconclusive"
    assert events[-1]["report"]["confirmed_findings"] == ["The mean is 9.75 (n=4)."]
    assert events[-1]["report"]["confidence"] == "low"
    assert any(e["event"] == "REPORT_STARTED" for e in events)


@pytest.mark.parametrize("verdict,expected",[("accept",1),("reject",0),("needs_more_evidence",0)])
async def test_critic_handling_and_context_separation(context,verdict,expected):
    provider = ScriptProvider(critic_verdicts=[verdict])
    events = await run_script(context,provider,max_critic_rounds=0)
    assert len(events[-1]["report"]["confirmed_findings"]) == expected
    prompts = [p for name,_,p in provider.inputs if name=="CriticResponse"]
    assert len(prompts)==1 and "Private investigation question" not in prompts[0]
    from app.llm_providers import _find_first_json_object
    batch = _find_first_json_object(prompts[0], required_key="evidence")
    assert "hypotheses" not in prompts[0]
    assert batch["evidence"]["s1"]["data"]["columns"] == ["mean", "n"]
    assert batch["evidence"]["s1"]["data"]["rows"] == [[9.75, 4]]


async def test_critic_followup_is_bounded(context):
    provider = ScriptProvider(critic_verdicts=["needs_more_evidence","accept"])
    events = await run_script(context,provider,max_critic_rounds=1)
    assert len([e for e in events if e["event"]=="CRITIC_REVIEW"])==2
    assert len(events[-1]["report"]["confirmed_findings"])==1
    assert events[-1]["metrics"]["llm_calls"]==10


async def test_critic_disabled_has_no_review_calls(context):
    provider=ScriptProvider()
    events=await run_script(context,provider,critic_enabled=False)
    assert not any(name=="CriticResponse" for name,_,_ in provider.inputs)
    assert events[-1]["report"]["confirmed_findings"]


async def test_missing_critic_verdict_fails_closed(context):
    class MissingVerdict(ScriptProvider):
        async def complete_json(self, **kwargs):
            if kwargs["schema_name"] == "CriticResponse":
                return '{"reviews": []}'
            return await super().complete_json(**kwargs)
    events=await run_script(context,MissingVerdict(),max_critic_rounds=0)
    assert not events[-1]["report"]["supporting_evidence"]
    assert events[-1]["report"]["conclusion"]=="inconclusive"


async def test_llm_request_budget_is_global_across_stages(context):
    events=await run_script(context,ScriptProvider(),max_llm_calls=2)
    assert events[-1]["status"]=="budget_exceeded"
    assert events[-1]["metrics"]["llm_calls"]==2
    assert events[-1]["report"]["conclusion"]=="inconclusive"


async def test_demo_handles_numeric_only_csv(context, tmp_path):
    path=tmp_path/"numbers.csv"
    path.write_text("measurement\n1.5\n2.5\n3.5\n",encoding="utf-8")
    context.store.load_csv("numbers",path)
    context.allowed_dataset_ids=["numbers"]
    loop=AgentLoop(Planner(LLMClient(context.settings,primary=MockLLMProvider())),build_default_registry(),context.settings)
    events=[e async for e in loop.run("numbers","What is the average measurement?",context)]
    assert events[-1]["status"]=="finished"
    assert "2.5" in events[-1]["report"]["answer"]


class NeverFinishProvider(ScriptProvider):
    """Reproduces the real failure: valid analyses, but no final decision."""
    async def complete_json(self, **kwargs):
        if kwargs["schema_name"] == "AgentDecision":
            self.inputs.append((kwargs["schema_name"], kwargs["system_prompt"], kwargs["user_prompt"]))
            self.actions += 1
            return json.dumps({"decision": {"type": "tool_call", "tool_name": "run_sql",
                "tool_parameters": {"dataset_id": "odd", "query":
                    f"SELECT AVG(metric) AS mean, COUNT(*) AS n FROM dataset_odd WHERE metric > {-self.actions}"}}})
        return await super().complete_json(**kwargs)


@pytest.mark.parametrize("verdict,expected", [("accept", 1), ("reject", 0), ("needs_more_evidence", 0)])
async def test_step_limit_reviews_existing_evidence_instead_of_dropping_it(context, verdict, expected):
    provider = NeverFinishProvider(critic_verdicts=[verdict])
    events = await run_script(context, provider, max_iterations=2)
    final = events[-1]
    assert final["status"] == "budget_exceeded"
    assert final["report"]["conclusion"] == "inconclusive"
    assert final["report"]["confidence"] == "low"
    assert len(final["report"]["supporting_evidence"]) == expected
    assert final["metrics"]["tool_calls"] == 2
    assert sum(name == "FinalReport" for name,_,_ in provider.inputs) == 1
    assert sum(name == "CriticResponse" for name,_,_ in provider.inputs) == 1
    assert all(e["event"] != "TOOL_CALL" for e in events[next(i for i,e in enumerate(events) if e["event"] == "REPORT_STARTED") + 1:])
    prompts = [p for name,_,p in provider.inputs if name == "AgentDecision"]
    from app.llm_providers import _find_first_json_object
    assert _find_first_json_object(prompts[-1], required_key="budget")["budget"]["actions_remaining_including_this_one"] == 1


async def test_provider_budget_reserves_calls_for_report_and_critic(context):
    provider = NeverFinishProvider()
    events = await run_script(context, provider, max_iterations=10, max_llm_calls=6)
    final = events[-1]
    assert final["status"] == "budget_exceeded"
    assert final["metrics"]["llm_calls"] == 6
    assert final["metrics"]["tool_calls"] == 2
    assert final["report"]["confirmed_findings"] == ["The mean is 9.75 (n=4)."]
    assert "reserved" in final["reason"]


async def test_tool_limit_still_produces_reviewed_partial_report(context):
    events = await run_script(context, NeverFinishProvider(), max_tool_calls=1)
    assert events[-1]["status"] == "budget_exceeded"
    assert events[-1]["metrics"]["tool_calls"] == 1
    assert events[-1]["report"]["supporting_evidence"][0]["evidence_ids"] == ["s1"]


async def test_tool_limit_does_not_block_a_final_decision(context):
    events = await run_script(context, ScriptProvider(), max_tool_calls=1)
    assert events[-1]["status"] == "finished"
    assert events[-1]["metrics"]["tool_calls"] == 1
    assert events[-1]["report"]["confirmed_findings"]


async def test_error_limit_without_evidence_does_not_invent_a_report(context):
    provider = ScriptProvider(bad_sql=True)
    events = await run_script(context, provider, max_tool_errors=1)
    assert events[-1]["status"] == "budget_exceeded"
    assert not events[-1]["report"]["supporting_evidence"]
    assert not any(name in {"FinalReport", "CriticResponse"} for name,_,_ in provider.inputs)


async def test_budget_report_with_critic_disabled_keeps_citation_checks(context):
    provider = NeverFinishProvider()
    events = await run_script(context, provider, max_iterations=1, critic_enabled=False)
    assert events[-1]["report"]["supporting_evidence"][0]["evidence_ids"] == ["s1"]
    assert not any(name == "CriticResponse" for name,_,_ in provider.inputs)
