import asyncio
import json
from pathlib import Path

import pytest

from app.answering import NarrativeAnswer, validate_narrative
from app.llm_schemas import EvidenceItem


@pytest.mark.parametrize("text,ids,valid", [
    ("The measured average is 72.836.",["c1"],True),
    ("The measured average is 9999.",["c1"],False),
    ("More studying causes better scores.",["c1"],False),
    ("The measured average is 72.836.",["invented"],False),
])
def test_narration_requires_known_facts_and_supported_numbers(text,ids,valid):
    facts=[EvidenceItem(id="c1",claim="The average is 72.836 from 450 rows.",evidence_ids=["s2"])]
    draft=NarrativeAnswer.model_validate({"sentences":[{"text":text,"finding_ids":ids}]})
    assert bool(validate_narrative(draft,facts))==valid


async def test_student_question_checks_study_and_attendance_and_cites_answer(tmp_path):
    from app.agent_engine import AgentLoop,Planner
    from app.config import Settings
    from app.critic import Critic
    from app.data import DatasetStore
    from app.llm_client import LLMClient
    from app.llm_providers import LLMProvider
    from app.tools import ToolContext,build_default_registry
    from app.provider_health import _cooldowns
    _cooldowns.clear()
    class Provider(LLMProvider):
        name="groq"
        async def complete_json(self, **kwargs):
            schema=kwargs["schema_name"]
            if schema=="AnalysisChoice":
                # Reproduces the old premature finish after subject averages.
                return '{"action":"finish","reason":"Subjects were compared."}'
            payload=json.loads(kwargs["user_prompt"].split("\nEvidence is keyed")[0])
            if schema=="NarrativeAnswer":
                ids=[f["id"] for f in payload["computed_findings"] if "study_hours_per_week" in f["text"] or "attendance_percentage" in f["text"]]
                return json.dumps({"sentences":[{"text":"More weekly study time was associated with higher scores, while attendance had a much weaker relationship. These observations do not prove causation.","finding_ids":ids}]})
            return json.dumps({"reviews":[{"claim_id":c["claim"]["id"],"verdict":"accept","reason":"Supported by the measured associations."} for c in payload["claims"]]})
    settings=Settings(_env_file=None,llm_provider="groq",cache_enabled=False,trace_dir=tmp_path/"traces",sandbox_dir=tmp_path/"sandbox")
    store=DatasetStore()
    try:
        store.load_csv("students",Path("sample_data/student_grades.csv"))
        client=LLMClient(settings,primary=Provider())
        critic=Critic(LLMClient(settings,primary=Provider(),metrics=client.metrics))
        loop=AgentLoop(Planner(client),build_default_registry(),settings,critic)
        events=[e async for e in loop.run("students","What is associated with higher student scores?",ToolContext(store,settings))]
        report=events[-1]["report"]
        assert "study" in report["answer"] and "attendance" in report["answer"]
        assert "History" not in report["answer"] and "English" not in report["answer"]
        assert report["answer_source"]=="ai_reviewed" and report["answer_sentences"][0]["evidence_ids"]==["s2"]
        assert events[-1]["metrics"]["llm_calls"]==3
        factors=report["measurements"][1]["rows"]
        study=next(r for r in factors if r["factor"]=="study_hours_per_week")
        assert study["upper_mean"]==pytest.approx(72.836,abs=.001)
        assert study["lower_mean"]==pytest.approx(66.474,abs=.001)
    finally:
        store.con.close()
        _cooldowns.clear()
