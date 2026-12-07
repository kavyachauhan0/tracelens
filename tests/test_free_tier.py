"""Free-tier recovery without real sleeps or provider requests."""
import json
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.llm_client import LLMClient
from app.llm_providers import GroqProvider, LLMProvider, LLMProviderError, _duration_seconds, _provider_error
from app.prompt_context import compact_profile, compact_result, compact_schema, dumps


@pytest.mark.parametrize("text,seconds", [("735ms", .735), ("7.66s", 7.66), ("1m2.5s", 62.5), ("2", 2), ("1h1m", 3660)])
def test_provider_duration_units(text, seconds):
    assert _duration_seconds(text) == seconds


def test_rate_error_uses_longest_server_reset_hint_without_leaking_org():
    exc = RuntimeError("Error code: 429: org_private on tokens per minute (TPM): Limit 8000, Used 3411, Requested 4687. Please try again in 735ms.")
    exc.response = SimpleNamespace(headers={"retry-after": "1", "x-ratelimit-reset-tokens": "9.5s"})
    error = _provider_error("Groq", exc)
    assert error.retryable and error.category == "rate_limited"
    assert error.retry_after_seconds == 9.5
    assert "org_private" not in str(error)


def test_oversized_request_is_not_retried_forever():
    error = _provider_error("Groq", RuntimeError("429 tokens per minute: Limit 8000, Used 0, Requested 9001"))
    assert not error.retryable and error.category == "request_too_large"


class Greeting(BaseModel):
    message: str


async def test_rate_wait_is_outside_request_timeout_and_resumes():
    class RateProvider(LLMProvider):
        name = "groq"
        calls = 0
        async def complete_json(self, **kwargs):
            self.calls += 1
            if self.calls < 3:
                raise LLMProviderError("Temporary limit", category="rate_limited", retry_after_seconds=.735)
            self.last_usage = {"input_tokens": 120, "output_tokens": 10}
            return '{"message":"resumed"}'
    waits, events = [], []
    async def fake_sleep(seconds):
        waits.append(seconds)
    settings = Settings(_env_file=None, llm_provider="mock", llm_max_retries=3,
                        llm_request_timeout_seconds=.1, llm_retry_min_wait_seconds=.001,
                        llm_retry_max_wait_seconds=.01)
    provider = RateProvider()
    client = LLMClient(settings, primary=provider, sleep=fake_sleep, event_callbacks=[events.append])
    result = await client.get_structured(system_prompt="", user_prompt="", schema=Greeting)
    assert result.message == "resumed" and provider.calls == 3
    assert waits[0] == pytest.approx(1.735) and waits[1] == 60
    assert [e["event"] for e in events] == ["RATE_LIMIT_WAIT", "RATE_LIMIT_RESUMED"] * 2
    assert client.metrics["llm_calls"] == 3 and client.metrics["rate_limit_waits"] == 2
    assert client.metrics["input_tokens"] == 120
    assert client.metrics["requests"][-1]["output_tokens"] == 10


async def test_rate_wait_respects_configured_bound():
    class RateProvider(LLMProvider):
        name = "groq"
        calls = 0
        async def complete_json(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise LLMProviderError("Temporary limit", category="rate_limited", retry_after_seconds=120)
            return '{"message":"ok"}'
    waits = []
    async def fake_sleep(seconds): waits.append(seconds)
    settings = Settings(_env_file=None, llm_provider="mock", llm_max_retries=2,
                        llm_rate_limit_max_wait_seconds=75)
    result = await LLMClient(settings, primary=RateProvider(), sleep=fake_sleep).get_structured(
        system_prompt="", user_prompt="", schema=Greeting)
    assert result.message == "ok" and waits == [75]


async def test_exhausted_retries_do_not_promise_another_automatic_resume():
    class BusyProvider(LLMProvider):
        name = "groq"
        async def complete_json(self, **kwargs):
            raise LLMProviderError("Temporary quota", category="rate_limited", retry_after_seconds=1)
    async def fake_sleep(seconds): pass
    settings = Settings(_env_file=None, llm_provider="mock", llm_max_retries=2)
    with pytest.raises(LLMProviderError) as caught:
        await LLMClient(settings, primary=BusyProvider(), sleep=fake_sleep).get_structured(
            system_prompt="", user_prompt="", schema=Greeting)
    assert caught.value.category == "rate_limit_exhausted"
    assert not caught.value.retryable and "bounded retries" in str(caught.value)


def test_schema_compaction_keeps_required_fields_and_property_names():
    schema = {"title":"Large schema", "type":"object", "required":["description"], "properties":{
        "description":{"type":"string","title":"Description","description":"Metadata"},
        "default":{"type":"number","default":1},
    }}
    compact = compact_schema(schema)
    assert compact["required"] == ["description"]
    assert compact["properties"] == {"description":{"type":"string"}, "default":{"type":"number"}}


def test_result_compaction_preserves_every_row_value_and_column():
    columns = ["a_long_metric_name", "a_long_segment_name", "missing"]
    rows = [{columns[0]: i + .125, columns[1]: "区域", columns[2]: None} for i in range(100)]
    original = {"columns": columns, "rows": rows}
    compact = compact_result(original)
    restored = [dict(zip(compact["columns"], row)) for row in compact["rows"]]
    assert restored == rows and original["rows"] == rows
    assert len(dumps(compact)) < len(dumps(original)) / 2


def test_profile_view_is_smaller_without_reclassifying_columns():
    profile = {"dataset_id":"unknown", "row_count":100, "columns":[{
        "name":"anything", "role":"categorical_dimension", "duckdb_type":"VARCHAR",
        "unique_count":4, "unique_ratio":.04, "null_percentage":0,
        "top_values":[{"value":str(i),"count":25,"frequency":.25} for i in range(4)]}]}
    compact = compact_profile(profile)
    assert compact["columns"][0]["name"] == "anything"
    assert compact["columns"][0]["role"] == "categorical_dimension"
    assert len(dumps(compact)) < len(dumps(profile))


async def test_groq_wire_request_has_compact_schema_and_output_bound():
    captured = {}
    def create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"message":"ok"}'))],
                               usage=SimpleNamespace(prompt_tokens=40, completion_tokens=8))
    provider = GroqProvider.__new__(GroqProvider)
    provider._model = "openai/gpt-oss-20b"
    provider._max_completion_tokens = 2048
    provider._reasoning_effort = "low"
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    result = await provider.complete_json(system_prompt="rules", user_prompt="hello",
                                          json_schema=Greeting.model_json_schema(), schema_name="Greeting")
    assert json.loads(result)["message"] == "ok"
    assert captured["max_completion_tokens"] == 2048
    assert captured["reasoning_effort"] == "low" and captured["tool_choice"] == "none"
    assert '"title"' not in captured["messages"][0]["content"]
    assert provider.last_usage == {"input_tokens":40, "output_tokens":8}
