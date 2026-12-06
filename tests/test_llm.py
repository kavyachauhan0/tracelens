"""
Tests for the LLM layer. TestMockProvider runs in ANY environment (zero
third-party deps in app/llm_providers.py's mock section). TestLLMClient
needs pydantic + tenacity + pytest-asyncio; it uses small fake providers
defined right here instead of real Gemini/Groq, so it never needs an API
key or network either — that's the whole reason LLMProvider is an interface.
"""

import json

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.llm_client import LLMClient, StructuredOutputError
from app.llm_providers import LLMProvider, LLMProviderError, MockLLMProvider, _extract_iteration, _find_first_json_object
from app.llm_providers import GeminiProvider, _gemini_compatible_schema
from app.llm_providers import _provider_error
from app.llm_schemas import AgentDecisionEnvelope
from types import SimpleNamespace

FAKE_PROFILE = {
    "dataset_id": "demo", "row_count": 100,
    "columns": [
        {"name": "order_id", "role": "identifier"},
        {"name": "revenue", "role": "numeric_measure"},
        {"name": "order_date", "role": "datetime"},
        {"name": "region", "role": "categorical_dimension"},
    ],
}


def _prompt(iteration: int = 0) -> str:
    return f'Question: "why?"\nProfile: {json.dumps(FAKE_PROFILE)}\nIteration: {iteration}'


def test_json_extraction_finds_the_profile_and_skips_malformed_braces():
    text = "{not valid json} some preamble " + json.dumps(FAKE_PROFILE) + " some trailer"
    assert _find_first_json_object(text, required_key="columns") == FAKE_PROFILE
    assert _find_first_json_object(json.dumps({"unrelated": True}), required_key="columns") is None


@pytest.mark.parametrize("text,expected", [('"iteration": 3', 3), ("Iteration=7", 7), ("no number here", 0)])
def test_extract_iteration(text, expected):
    assert _extract_iteration(text) == expected


# --------------------------------------------------------------------------
# Mock provider — every response derived from the real profile, never a
# fixed column name
# --------------------------------------------------------------------------

class TestMockProvider:
    @pytest.fixture
    def provider(self):
        return MockLLMProvider()

    async def test_question_mapping_uses_real_columns(self, provider):
        raw = await provider.complete_json(system_prompt="", user_prompt=_prompt(), json_schema={}, schema_name="QuestionMapping")
        data = json.loads(raw)
        assert data["target_metric_column"] == "revenue"
        assert data["time_column"] == "order_date"
        assert data["needs_clarification"] is False

    async def test_question_mapping_without_numeric_column_asks_for_clarification(self, provider):
        profile = {"dataset_id": "x", "columns": [{"name": "a", "role": "categorical_dimension"}]}
        raw = await provider.complete_json(system_prompt="", user_prompt=f"Profile: {json.dumps(profile)}", json_schema={}, schema_name="QuestionMapping")
        assert json.loads(raw)["needs_clarification"] is True

    async def test_demo_decision_uses_previous_results_instead_of_iteration(self, provider):
        state = {"dataset_profile": FAKE_PROFILE, "iteration": 99, "observations": []}
        raw = await provider.complete_json(system_prompt="", user_prompt=json.dumps(state), json_schema={}, schema_name="AgentDecision")
        first = json.loads(raw)["decision"]
        assert first["type"] == "tool_call"
        dimension = first["tool_parameters"]["parameters"]["group_col"]
        state["observations"].append({"parameters": {"parameters": {"group_col": dimension}}})
        for c in FAKE_PROFILE["columns"]:
            if c.get("role") == "categorical_dimension" and c["name"] != dimension:
                state["observations"].append({"parameters": {"parameters": {"group_col": c["name"]}}})
        raw = await provider.complete_json(system_prompt="", user_prompt=json.dumps(state), json_schema={}, schema_name="AgentDecision")
        assert json.loads(raw)["decision"]["type"] == "final"

    async def test_agent_decision_parameters_reference_real_columns(self, provider):
        raw = await provider.complete_json(system_prompt="", user_prompt=_prompt(iteration=1), json_schema={}, schema_name="AgentDecision")
        params = json.loads(raw)["decision"]["tool_parameters"]["parameters"]
        column_names = {c["name"] for c in FAKE_PROFILE["columns"]}
        assert params["metric_col"] in column_names and params["group_col"] in column_names


# --------------------------------------------------------------------------
# LLMClient: retry, fallback, validation+repair — fake providers, no API key
# or network needed for any of this.
# --------------------------------------------------------------------------

class Greeting(BaseModel):
    message: str


class FakeProvider(LLMProvider):
    """One configurable fake covering every scenario below: fail N times
    then succeed, or return a wrong shape N times then the right one."""

    name = "fake"

    def __init__(self, *, fail_times: int = 0, wrong_shape_times: int = 0, response: dict | None = None):
        self.fail_times = fail_times
        self.wrong_shape_times = wrong_shape_times
        self.response = response or {"message": "ok"}
        self.call_count = 0

    async def complete_json(self, **kwargs):
        self.call_count += 1
        if self.call_count <= self.fail_times:
            raise LLMProviderError("simulated failure")
        if self.call_count <= self.fail_times + self.wrong_shape_times:
            return json.dumps({"totally": "wrong shape"})
        return json.dumps(self.response)


def _fast_settings(**overrides) -> Settings:
    defaults = dict(llm_provider="mock", llm_max_retries=2, llm_retry_min_wait_seconds=0.001, llm_retry_max_wait_seconds=0.01)
    return Settings(_env_file=None, **{**defaults, **overrides})


class TestLLMClient:
    async def test_succeeds_on_first_try(self):
        provider = FakeProvider(response={"message": "hi"})
        result = await LLMClient(settings=_fast_settings(), primary=provider).get_structured(
            system_prompt="", user_prompt="", schema=Greeting
        )
        assert result.message == "hi" and provider.call_count == 1

    async def test_retries_transient_failure_then_succeeds(self):
        provider = FakeProvider(fail_times=1, response={"message": "recovered"})
        result = await LLMClient(settings=_fast_settings(llm_max_retries=3), primary=provider).get_structured(
            system_prompt="", user_prompt="", schema=Greeting
        )
        assert result.message == "recovered" and provider.call_count == 2

    async def test_falls_back_to_secondary_when_primary_exhausts_retries(self):
        primary, fallback = FakeProvider(fail_times=99), FakeProvider(response={"message": "from fallback"})
        result = await LLMClient(settings=_fast_settings(), primary=primary, fallback=fallback).get_structured(
            system_prompt="", user_prompt="", schema=Greeting
        )
        assert result.message == "from fallback"
        assert primary.call_count == 2  # exhausted its configured retries
        assert fallback.call_count == 1

    async def test_raises_provider_error_when_no_fallback_and_primary_fails(self):
        client = LLMClient(settings=_fast_settings(), primary=FakeProvider(fail_times=99))
        with pytest.raises(LLMProviderError):
            await client.get_structured(system_prompt="", user_prompt="", schema=Greeting)

    async def test_repairs_once_on_bad_shape_then_gives_up_if_still_wrong(self):
        # One bad shape then correct -> succeeds after the repair prompt.
        provider = FakeProvider(wrong_shape_times=1, response={"message": "fixed"})
        client = LLMClient(settings=_fast_settings(), primary=provider)
        result = await client.get_structured(system_prompt="", user_prompt="", schema=Greeting)
        assert result.message == "fixed" and provider.call_count == 2

        # Always wrong shape -> gives up after one repair attempt, not an
        # unbounded loop.
        always_wrong = FakeProvider(wrong_shape_times=99)
        client2 = LLMClient(settings=_fast_settings(), primary=always_wrong)
        with pytest.raises(StructuredOutputError):
            await client2.get_structured(system_prompt="", user_prompt="", schema=Greeting)
        assert always_wrong.call_count == 2


async def test_gemini_next_action_union_uses_json_schema_api():
    from google.genai import types
    schema = AgentDecisionEnvelope.model_json_schema()
    adapted = _gemini_compatible_schema(schema)
    assert "oneOf" in adapted["properties"]["decision"]
    assert "discriminator" not in adapted["properties"]["decision"]
    assert adapted["$defs"]["ToolCallDecision"]["properties"]["type"]["enum"] == ["tool_call"]
    assert adapted["$defs"]["ToolCallDecision"]["properties"]["tool_parameters"]["additionalProperties"] is True
    expected = {"decision":{"type":"tool_call","tool_name":"run_sql",
                             "tool_parameters":{"dataset_id":"demo","query":"SELECT 1"}}}
    def generate(**kwargs):
        config = kwargs["config"]
        assert "response_schema" not in config
        # Exercise the real SDK config parser without sending an API request.
        parsed = types.GenerateContentConfig.model_validate(config)
        assert parsed.response_json_schema == adapted
        return SimpleNamespace(text=json.dumps(expected))
    provider = GeminiProvider.__new__(GeminiProvider)
    provider._model = "test-model"
    provider._client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    raw = await provider.complete_json(system_prompt="test", user_prompt="test", json_schema=schema, schema_name="AgentDecision")
    decision = AgentDecisionEnvelope.model_validate_json(raw).decision
    assert decision.tool_parameters["query"] == "SELECT 1"


async def test_daily_quota_is_actionable_and_not_retried():
    error = _provider_error("Gemini", RuntimeError(
        "429 RESOURCE_EXHAUSTED: Generate content requests per day limit exceeded on Free Tier; quotaValue: 20"))
    assert not error.retryable and error.category == "daily_quota_exhausted"
    assert "Evidence tab" in str(error) and "quotaValue" not in str(error)
    class QuotaProvider(LLMProvider):
        name = "quota"
        calls = 0
        async def complete_json(self, **kwargs):
            self.calls += 1
            raise error
    provider = QuotaProvider()
    with pytest.raises(LLMProviderError, match="daily request quota"):
        await LLMClient(_fast_settings(llm_max_retries=4), primary=provider).get_structured(
            system_prompt="", user_prompt="", schema=Greeting)
    assert provider.calls == 1


def test_short_rate_limit_remains_retryable():
    error = _provider_error("Gemini", RuntimeError("429: rate limit reached; retry in 2 seconds"))
    assert error.retryable
