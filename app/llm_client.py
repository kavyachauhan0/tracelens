"""Schema-validated model requests with bounded Groq -> Gemini failover.

The workflow shares one request budget across roles, retries and fallback.
A cooled-down primary is skipped while the configured secondary remains usable.
"""

import logging
import json
import asyncio
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from app.config import Settings, get_settings
from app.provider_health import unavailable, record_failure
from app.llm_providers import LLMProvider, LLMProviderError, MockLLMProvider

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def _normalise_json_payload(raw: str, schema_name: str) -> object:
    """Remove harmless provider formatting differences before validation."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text
    if schema_name == "HypothesesResponse" and isinstance(payload, list):
        return {"hypotheses": payload}
    if schema_name == "FinalReport" and isinstance(payload, dict) and isinstance(payload.get("report"), dict):
        return payload["report"]
    return payload


class StructuredOutputError(Exception):
    """Raised when the LLM's response can't be validated into the requested
    schema even after one repair attempt. The loop records an explicit
    terminal failure/inconclusive report rather than inventing an answer."""


def _build_provider(name: str, settings: Settings) -> LLMProvider:
    if name == "mock":
        return MockLLMProvider()
    if name == "gemini":
        from app.llm_providers import GeminiProvider

        return GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model,
                              max_output_tokens=settings.gemini_max_output_tokens,
                              timeout_seconds=settings.gemini_request_timeout_seconds)
    if name == "groq":
        from app.llm_providers import GroqProvider

        return GroqProvider(api_key=settings.groq_api_key, model=settings.groq_model,
                            max_completion_tokens=settings.groq_max_completion_tokens,
                            reasoning_effort=settings.groq_reasoning_effort)
    raise ValueError(f"Unknown LLM provider: {name!r}")


class LLMClient:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        primary: LLMProvider | None = None,
        fallback: LLMProvider | None = None,
        metrics: dict | None = None,
        event_callbacks: list | None = None,
        sleep=None,
    ):
        """primary/fallback are override hooks for tests — pass
        `LLMClient(primary=MockLLMProvider())` to sidestep Settings/env vars
        entirely rather than needing a real provider config just to test the
        retry/validation logic in this file."""
        self.settings = settings or get_settings()
        self.metrics = metrics if metrics is not None else {"llm_calls": 0, "by_provider": {}}
        self.event_callbacks = event_callbacks if event_callbacks is not None else []
        self.sleep = sleep or asyncio.sleep
        self.last_provider = None
        self._response_provider = None
        secondary = None
        if self.settings.llm_provider == "groq" and self.settings.gemini_fallback_enabled and self.settings.gemini_api_key:
            secondary = "gemini"
        elif self.settings.llm_provider == "gemini" and self.settings.groq_fallback_enabled and self.settings.groq_api_key:
            secondary = "groq"
        self.primary = primary
        if self.primary is None:
            try:
                self.primary = _build_provider(self.settings.llm_provider, self.settings)
            except LLMProviderError:
                if secondary is None and fallback is None:
                    raise
        self.fallback = fallback
        if self.fallback is None and primary is None and secondary:
            try:
                self.fallback = _build_provider(secondary, self.settings)
            except LLMProviderError:
                pass
        if self.primary is None and self.fallback is None:
            raise LLMProviderError("Neither configured provider is available.", retryable=False)

    def provider_settings(self, provider):
        return self.settings.model_copy(update={"llm_provider": provider.name})

    def _ready(self, provider):
        return provider is not None and (provider.name not in {"groq", "gemini"} or not unavailable(self.provider_settings(provider)))

    def available(self):
        return self._ready(self.primary) or self._ready(self.fallback)

    async def get_structured(
        self, *, system_prompt: str, user_prompt: str, schema: type[T], schema_name: str | None = None
    ) -> T:
        """Call the LLM and return a validated instance of `schema`.

        Raises StructuredOutputError if two attempts (original + one
        repair) both fail validation. Raises LLMProviderError (unhandled by
        this method) only if BOTH primary and fallback exhaust their
        retries without producing any response at all.
        """
        schema_name = schema_name or schema.__name__
        json_schema = schema.model_json_schema()
        def validate(raw):
            result = schema.model_validate(_normalise_json_payload(raw, schema_name))
            self.last_provider = self._response_provider
            self.metrics.setdefault("validated_responses", []).append({"schema":schema_name,"provider":self.last_provider})
            return result


        raw = await self._call_with_fallback(system_prompt, user_prompt, json_schema, schema_name)

        try:
            return validate(raw)
        except ValidationError as first_error:
            logger.warning(
                "Structured output for %s failed validation, attempting one repair: %s", schema_name, first_error
            )
            repair_prompt = (
                f"{user_prompt}\n\nYour previous response did not match the required JSON schema. "
                f"Validation error:\n{first_error}\n\nRespond again with ONLY corrected JSON matching the "
                "schema — no commentary, no markdown code fences."
            )
            raw_repair = await self._call_with_fallback(system_prompt, repair_prompt, json_schema, schema_name)
            try:
                return validate(raw_repair)
            except ValidationError as second_error:
                raise StructuredOutputError(
                    f"{schema_name}: LLM output failed schema validation twice in a row. "
                    f"First error: {first_error}. After one repair attempt: {second_error}."
                ) from second_error

    async def _call_with_fallback(self, system_prompt: str, user_prompt: str, json_schema: dict, schema_name: str) -> str:
        error = None
        for provider in (self.primary, self.fallback):
            if not self._ready(provider):
                continue
            if provider is self.fallback:
                message = {"event":"PROVIDER_FALLBACK","from_provider":self.primary.name if self.primary else self.settings.llm_provider,
                           "to_provider":provider.name,"reason":getattr(error,"category","primary_unavailable")}
                for callback in self.event_callbacks:
                    callback(message)
            try:
                raw = await self._call_with_retry(provider, system_prompt, user_prompt, json_schema, schema_name)
                self._response_provider = provider.name
                return raw
            except LLMProviderError as exc:
                error = exc
                if self.fallback is not None and provider.name in {"groq","gemini"}:
                    record_failure(self.provider_settings(provider), exc)
                logger.info("Provider %s unavailable (%s).", provider.name, exc.category)
        if error:
            raise error
        raise LLMProviderError("Configured providers are cooling down or unavailable.",retryable=False,category="provider_cooldown")

    async def _call_with_retry(
        self, provider: LLMProvider, system_prompt: str, user_prompt: str, json_schema: dict, schema_name: str
    ) -> str:
        settings = self.settings
        waiting = False
        backoff = wait_exponential_jitter(initial=settings.llm_retry_min_wait_seconds,
                                         max=settings.llm_retry_max_wait_seconds)
        def emit(event):
            for callback in self.event_callbacks:
                callback(event)

        def retry_delay(retry_state):
            exc = retry_state.outcome.exception()
            delay = backoff(retry_state)
            if isinstance(exc, LLMProviderError) and exc.category == "rate_limited":
                delay = max(delay, (exc.retry_after_seconds or 1) + 1)
                if retry_state.attempt_number >= 2:
                    # A repeated short hint can be too optimistic while an
                    # organization's token bucket is still recovering.
                    delay = max(delay, 60)
                delay = min(delay, settings.llm_rate_limit_max_wait_seconds)
            return delay

        def before_sleep(retry_state):
            nonlocal waiting
            exc = retry_state.outcome.exception()
            if isinstance(exc, LLMProviderError) and exc.category == "rate_limited":
                waiting = True
                seconds = retry_state.next_action.sleep
                self.metrics["rate_limit_waits"] = self.metrics.get("rate_limit_waits", 0) + 1
                self.metrics["rate_limit_wait_seconds"] = round(self.metrics.get("rate_limit_wait_seconds", 0) + seconds, 2)
                emit({"event": "RATE_LIMIT_WAIT", "provider": provider.name, "seconds": round(seconds, 1),
                      "note": "Waiting for the free per-minute allowance; this investigation will resume automatically."})

        async def counted_call(**kwargs):
            nonlocal waiting
            if waiting:
                emit({"event": "RATE_LIMIT_RESUMED", "provider": provider.name})
                waiting = False
            if self.metrics["llm_calls"] >= settings.max_llm_calls:
                raise StructuredOutputError("LLM call budget exhausted.")
            self.metrics["llm_calls"] += 1
            counts = self.metrics["by_provider"]
            counts[provider.name] = counts.get(provider.name, 0) + 1
            request = {"provider": provider.name, "schema": schema_name}
            self.metrics.setdefault("requests", []).append(request)
            try:
                timeout = settings.gemini_request_timeout_seconds if provider.name=="gemini" else settings.llm_request_timeout_seconds
                raw = await asyncio.wait_for(provider.complete_json(**kwargs), timeout)
                request["success"] = True
                if provider.last_usage:
                    for key, count in provider.last_usage.items():
                        self.metrics[key] = self.metrics.get(key, 0) + count
                        request[key] = count
                return raw
            except asyncio.TimeoutError as exc:
                request.update(success=False, error_category="request_timeout")
                raise LLMProviderError("Provider request timed out.", retryable=False, category="request_timeout") from exc
            except LLMProviderError as exc:
                request.update(success=False, error_category=exc.category)
                raise

        retrying_call = retry(
            stop=stop_after_attempt(settings.llm_max_retries),
            wait=retry_delay,
            before_sleep=before_sleep,
            sleep=self.sleep,
            retry=retry_if_exception(lambda exc: isinstance(exc, LLMProviderError) and exc.retryable),
            reraise=True,  # re-raise the underlying LLMProviderError, not tenacity's RetryError,
            # so _call_with_fallback's `except LLMProviderError` above actually catches it.
        )(counted_call)
        try:
            return await retrying_call(
                system_prompt=system_prompt, user_prompt=user_prompt, json_schema=json_schema, schema_name=schema_name
            )
        except LLMProviderError as exc:
            if exc.category == "rate_limited":
                raise LLMProviderError(
                    f"{provider.name} free per-minute allowance is still unavailable after bounded retries. "
                    "Try again after the allowance resets; completed analyses remain in Evidence.",
                    retryable=False, category="rate_limit_exhausted",
                    retry_after_seconds=exc.retry_after_seconds) from exc
            raise
