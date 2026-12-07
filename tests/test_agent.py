"""Bounded workflow regression tests: real SQL, injected provider failures, no network."""
import asyncio
import json
from pathlib import Path

import pytest

from app.agent_engine import AgentLoop, Planner
from app.config import Settings
from app.critic import Critic
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.llm_providers import LLMProvider, LLMProviderError
from app.provider_health import _cooldowns
from app.tools import ToolContext, build_default_registry


@pytest.fixture
def context(tmp_path):
    _cooldowns.clear()
    source = tmp_path / "odd.csv"
    source.write_text("segment,control,metric,second\na,x,10.5,21\na,y,20.5,41\nb,x,3.5,7\nb,y,4.5,9\n", encoding="utf-8")
    store = DatasetStore()
    store.load_csv("odd", source)
    settings = Settings(_env_file=None, llm_provider="groq", groq_api_key="unused-test-key",
        trace_dir=tmp_path/"traces", sandbox_dir=tmp_path/"sandbox", cache_dir=tmp_path/"cache")
    yield ToolContext(store, settings, allowed_dataset_ids=["odd"])
    store.con.close()
    _cooldowns.clear()


class ScriptProvider(LLMProvider):
    name = "groq"
    def __init__(self, choice=None, error=None, critic_error=None, verdict="accept", invalid=False):
        self.choice = choice or {"action":"finish", "reason":"Baseline is sufficient."}
        self.error, self.critic_error, self.verdict, self.invalid = error, critic_error, verdict, invalid
        self.inputs = []

    async def complete_json(self, **kwargs):
        self.inputs.append(kwargs)
        if kwargs["schema_name"] == "AnalysisChoice":
            if self.error:
                raise self.error
            if self.invalid:
                return "not JSON"
            return json.dumps(self.choice)
        if kwargs["schema_name"] == "NarrativeAnswer":
            payload = json.loads(kwargs["user_prompt"])
            fact = payload["computed_findings"][0]
            return json.dumps({"sentences":[{"text":fact["text"],"finding_ids":[fact["id"]]}]})
        assert kwargs["schema_name"] == "CriticResponse"
        if self.critic_error:
            raise self.critic_error
        from app.llm_providers import _find_first_json_object
        batch = _find_first_json_object(kwargs["user_prompt"], required_key="claims")
        return json.dumps({"reviews":[{"claim_id":c["claim"]["id"], "verdict":self.verdict, "reason":"Scoped measurement checked."} for c in batch["claims"]]})


async def run(context, provider=None, **kwargs):
    planner = critic = None
    if provider:
        client = LLMClient(context.settings, primary=provider)
        planner = Planner(client)
        critic = Critic(LLMClient(context.settings, primary=provider, metrics=client.metrics))
    loop = AgentLoop(planner, build_default_registry(), context.settings, critic=critic)
    return [e async for e in loop.run("odd", "Private question: mean metric by segment", context,
        selections=kwargs.pop("selections", {"metric":"metric", "group":"segment"}), **kwargs)]


async def test_local_report_uses_actual_values_and_no_api(context):
    final = (await run(context))[-1]
    assert final["status"] == "finished" and final["metrics"]["llm_calls"] == 0
    report = final["report"]
    assert report["ai_status"] == "local_only" and report["reviewed_evidence"] == []
    assert "9.75" in report["answer"] and "15.5" in report["answer"]
    assert report["measurements"][0]["rows"][0]["mean"] == 9.75
    assert all(c["evidence_ids"] == ["s1"] for c in report["supporting_evidence"])
    trace = json.loads(next(context.settings.trace_dir.glob("*.json")).read_text())
    assert trace["version"] == 2 and trace["steps"]


async def test_two_roles_three_calls_and_separate_critic_context(context):
    provider = ScriptProvider()
    final = (await run(context, provider))[-1]
    assert final["metrics"]["llm_calls"] == 3
    assert final["report"]["ai_status"] == "reviewed" and final["report"]["reviewed_evidence"]
    assert [p["schema_name"] for p in provider.inputs] == ["AnalysisChoice", "NarrativeAnswer", "CriticResponse"]
    assert "Private question" not in provider.inputs[-1]["user_prompt"]
    assert "9.75" in provider.inputs[-1]["user_prompt"]


@pytest.mark.parametrize("category", ["rate_limited", "daily_quota_exhausted", "authentication_error", "request_too_large"])
async def test_provider_failure_keeps_local_results_and_stops_retry_storm(context, category):
    provider = ScriptProvider(error=LLMProviderError("Unavailable", retryable=True, category=category))
    first = (await run(context, provider))[-1]
    assert first["status"] == "finished" and "9.75" in first["report"]["answer"]
    assert first["metrics"]["llm_calls"] == 1 and first["report"]["ai_status"] == "local_only"
    second = (await run(context, provider))[-1]
    assert second["metrics"]["llm_calls"] == 0 and len(provider.inputs) == 1


async def test_timeout_keeps_results(context):
    class Slow(ScriptProvider):
        async def complete_json(self, **kwargs):
            await asyncio.sleep(1)
    context.settings.llm_request_timeout_seconds = .01
    final = (await run(context, Slow()))[-1]
    assert final["metrics"]["llm_calls"] == 1 and "9.75" in final["report"]["answer"]


async def test_invalid_json_repairs_once_then_returns_local_result(context):
    final = (await run(context, ScriptProvider(invalid=True)))[-1]
    assert final["metrics"]["llm_calls"] == 2
    assert final["report"]["ai_status"] == "local_only" and final["report"]["supporting_evidence"]


async def test_critic_failure_preserves_measurements_without_false_review(context):
    final = (await run(context, ScriptProvider(critic_error=LLMProviderError("Quota"))))[-1]
    assert final["metrics"]["llm_calls"] == 3 and final["report"]["ai_status"] == "investigator_only"
    assert final["report"]["measurements"] and not final["report"]["reviewed_evidence"]


@pytest.mark.parametrize("verdict", ["reject", "needs_more_evidence"])
async def test_flagged_findings_remain_distinct_from_accepted_findings(context, verdict):
    final = (await run(context, ScriptProvider(verdict=verdict)))[-1]
    assert final["report"]["supporting_evidence"] and final["report"]["measurements"]
    assert not final["report"]["reviewed_evidence"]
    assert all(r["verdict"] == verdict for r in final["report"]["critic_reviews"])


async def test_reviewed_cache_reuses_results_without_calls(context):
    provider = ScriptProvider()
    await run(context, provider)
    final = (await run(context, provider))[-1]
    assert final["metrics"]["llm_calls"] == 0 and final["metrics"]["tool_calls"] == 0
    assert final["report"]["cached"] and len(provider.inputs) == 3
    assert final["report"]["measurements"][0]["rows"][0]["mean"] == 9.75


async def test_changed_content_invalidates_cache(context, tmp_path):
    provider = ScriptProvider()
    await run(context, provider)
    path = tmp_path/"new.csv"
    path.write_text("segment,control,metric,second\na,x,100.5,201\nb,x,200.5,401\n")
    context.store.load_csv("odd", path)
    context._profile_cache.clear()
    final = (await run(context, provider))[-1]
    assert not final["report"]["cached"] and final["metrics"]["llm_calls"] == 3
    assert "150.5" in final["report"]["answer"]


async def test_corrupt_cache_is_ignored(context):
    provider = ScriptProvider()
    await run(context, provider)
    next(context.settings.cache_dir.glob("*.json")).write_text("broken JSON")
    final = (await run(context, provider))[-1]
    assert final["metrics"]["llm_calls"] == 3 and not final["report"]["cached"]


async def test_invalid_followup_cannot_destroy_baseline(context):
    provider = ScriptProvider(choice={"action":"mix", "column":"invented"})
    final = (await run(context, provider))[-1]
    assert final["metrics"]["tool_errors"] == 1 and final["metrics"]["tool_calls"] == 2
    assert "9.75" in final["report"]["answer"]


async def test_global_request_budget_includes_critic_repairs(context):
    class InvalidCritic(ScriptProvider):
        async def complete_json(self, **kwargs):
            if kwargs["schema_name"] == "CriticResponse":
                self.inputs.append(kwargs)
                return "not JSON"
            return await super().complete_json(**kwargs)
    final = (await run(context, InvalidCritic()))[-1]
    assert final["metrics"]["llm_calls"] == 4 and final["report"]["measurements"]


async def test_ai_can_choose_real_correlation(context):
    final = (await run(context, ScriptProvider(choice={"action":"correlate", "column":"second"})))[-1]
    assert final["metrics"]["tool_calls"] == 2
    assert final["report"]["measurements"][1]["rows"][0]["pearson_r"] == pytest.approx(1)


async def test_explicit_control_runs_composition_even_without_ai(context):
    final = (await run(context, selections={"metric":"metric", "group":"segment", "control":"control"}))[-1]
    mix = final["report"]["measurements"][1]
    assert mix["contrast"]["observed_gap"] == 11.5
    assert mix["contrast"]["mix_gap"] == 0
    assert mix["excluded_rows"] == 0


@pytest.mark.parametrize("name", ["ecommerce_orders", "support_tickets", "student_grades", "subscription_churn", "website_traffic"])
async def test_local_mode_completes_across_five_schemas(context, name):
    context.settings.llm_provider = "mock"
    context.store.load_csv("odd", Path("sample_data")/f"{name}.csv")
    context._profile_cache.clear()
    metrics={"ecommerce_orders":"total_amount","support_tickets":"resolution_time_hours","student_grades":"score","subscription_churn":"is_churned","website_traffic":"Page Views"}
    final = (await run(context, selections={"metric":metrics[name]}))[-1]
    assert final["status"] == "finished" and final["report"]["supporting_evidence"]
    assert final["metrics"]["tool_errors"] == 0
