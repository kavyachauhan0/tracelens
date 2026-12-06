"""
Tests for the agent layer. The loop tests run against REAL sample_data/*.csv
through the real tool registry, with the mock LLM provider standing in for
Gemini/Groq — so the full plan -> tool -> observe -> report cycle is
exercised without any API key or network call.
"""

from pathlib import Path

import pytest

from app.agent_engine import AgentLoop, Planner, _normalize_tool_call, evidence_is_sufficient
from app.agent_state import InvestigationState, update_hypotheses
from app.config import Settings
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.llm_providers import MockLLMProvider
from app.llm_schemas import Hypothesis, Observation, ToolCallDecision
from app.tools import ToolContext, build_default_registry

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


class TestState:
    def test_duplicate_action_detection(self):
        state = InvestigationState(investigation_id="i1", dataset_id="d1", question="why?")
        state.record_action("run_sql", {"query": "SELECT 1"})
        assert state.is_duplicate_action("run_sql", {"query": "SELECT 1"})
        assert not state.is_duplicate_action("run_sql", {"query": "SELECT 2"})


class TestHypothesesUpdate:
    def test_execution_success_is_not_support(self):
        h = Hypothesis(id="h1", description="test", confidence=0.6)
        for _ in range(3):
            update_hypotheses([h], Observation(tool="t", parameters={}, result_summary="ok", success=True, hypothesis_ids=["h1"]))
        assert h.status == "open" and h.confidence == 0.6

    def test_execution_failure_is_not_refutation(self):
        h = Hypothesis(id="h1", description="test", confidence=0.4)
        for _ in range(3):
            update_hypotheses([h], Observation(tool="t", parameters={}, result_summary="fail", success=False, hypothesis_ids=["h1"]))
        assert h.status == "open" and h.confidence == 0.4

    def test_untargeted_hypothesis_unaffected(self):
        h = Hypothesis(id="h1", description="test", confidence=0.5)
        update_hypotheses([h], Observation(tool="t", parameters={}, result_summary="ok", success=True, hypothesis_ids=["h2"]))
        assert h.confidence == 0.5


class TestStopping:
    def test_insufficient_with_no_observations(self):
        assert not evidence_is_sufficient(InvestigationState(investigation_id="i1", dataset_id="d1", question="why?"))

    def test_success_without_values_is_insufficient(self):
        state = InvestigationState(investigation_id="i1", dataset_id="d1", question="why?")
        state.observations.append(Observation(tool="t", parameters={}, result_summary="ok", success=True))
        assert not evidence_is_sufficient(state)

    def test_insufficient_if_all_failed(self):
        state = InvestigationState(investigation_id="i1", dataset_id="d1", question="why?")
        state.observations.append(Observation(tool="t", parameters={}, result_summary="fail", success=False))
        assert not evidence_is_sufficient(state)

    def test_normalizes_flat_analysis_call(self):
        decision = _normalize_tool_call(
            ToolCallDecision(
                tool_name="calculate_correlation",
                tool_parameters={"col_x": "study_hours_per_week", "col_y": "score"},
                reasoning="measure relationship",
                expected_information_gain=0.5,
            ),
            "student_grades",
        )
        assert decision.tool_name == "run_analysis"
        assert decision.tool_parameters == {
            "tool_name": "calculate_correlation",
            "parameters": {
                "dataset_id": "student_grades",
                "col_x": "study_hours_per_week",
                "col_y": "score",
            },
        }


@pytest.fixture
def tool_context(tmp_path):
    store = DatasetStore(":memory:")
    store.load_csv("churn", SAMPLE_DIR / "subscription_churn.csv")
    settings = Settings(_env_file=None, plot_dir=tmp_path / "plots", max_iterations=6, max_tool_calls=6)
    return ToolContext(store=store, settings=settings)


@pytest.fixture
def planner():
    return Planner(LLMClient(primary=MockLLMProvider()))


class TestPlannerWithMock:
    async def test_map_question_uses_real_profile(self, planner, tool_context):
        profile = tool_context.get_profile("churn").to_llm_json()
        mapping = await planner.map_question("Why is churn rising?", profile)
        assert mapping.target_metric_column in {c["name"] for c in profile["columns"]}

    async def test_generate_hypotheses(self, planner, tool_context):
        profile = tool_context.get_profile("churn").to_llm_json()
        mapping = await planner.map_question("Why is churn rising?", profile)
        hyps = await planner.generate_hypotheses("Why is churn rising?", mapping.model_dump(), profile)
        assert len(hyps.hypotheses) >= 1


class TestAgentLoopEndToEnd:
    async def test_full_run_against_real_data(self, tool_context):
        registry = build_default_registry()
        loop = AgentLoop(planner=Planner(LLMClient(primary=MockLLMProvider())), registry=registry, settings=tool_context.settings)

        events = [event async for event in loop.run("churn", "Why is churn rising?", tool_context)]
        event_types = [e["event"] for e in events]

        assert event_types[0] == "STARTED"
        assert "PROFILED_DATA" in event_types
        assert "MAPPED_QUESTION" in event_types
        assert event_types[-1] == "FINISHED"
        assert events[-1]["status"] in {"finished", "budget_exceeded"}

    async def test_two_different_datasets_both_complete(self, tmp_path):
        for name in ("ecommerce_orders", "support_tickets"):
            store = DatasetStore(":memory:")
            store.load_csv("d", SAMPLE_DIR / f"{name}.csv")
            settings = Settings(_env_file=None, plot_dir=tmp_path / f"plots_{name}", max_iterations=6, max_tool_calls=6)
            context = ToolContext(store=store, settings=settings)
            loop = AgentLoop(
                planner=Planner(LLMClient(primary=MockLLMProvider())),
                registry=build_default_registry(),
                settings=settings,
            )
            events = [event async for event in loop.run("d", "Why did this change?", context)]
            assert events[-1]["event"] == "FINISHED"
