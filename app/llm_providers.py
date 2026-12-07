"""
Every LLM backend this project can call, in one file. A provider's only
job is: given a system prompt, a user prompt, and a JSON Schema, return raw
JSON text attempting to match that schema. It does NOT validate against a
Pydantic model (that's app/llm_client.py's job, shared across every
provider so validation + repair-retry logic isn't duplicated three times)
and it does NOT know anything about datasets, tools, or the agent loop.

Three implementations: MockLLMProvider (explicit offline mode — zero dependencies,
network-free, derives every response from the real DatasetProfile embedded
in the prompt so it's a meaningful generality check, not a rubber stamp),
GroqProvider (primary real backend), GeminiProvider (fallback).
"""

import asyncio
import json
import re
from abc import ABC, abstractmethod
from app.prompt_context import dumps, compact_schema


class LLMProviderError(Exception):
    """Raised when a provider call fails in a way its own retries couldn't
    fix — network error, auth failure, content filtered, etc.
    app/llm_client.py catches this to decide whether to fall back."""

    def __init__(self, message: str, *, retryable: bool = True, category: str = "provider_error",
                 retry_after_seconds: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.category = category
        self.retry_after_seconds = retry_after_seconds


def _duration_seconds(value) -> float | None:
    """Parse provider durations such as 735ms, 7.66s or 1m2.5s."""
    if value is None:
        return None
    text = str(value).strip().lower()
    try:
        return max(0, float(text))
    except ValueError:
        matches = re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", text)
        if not matches:
            return None
        return sum(float(number) * {"ms": .001, "s": 1, "m": 60, "h": 3600}[unit] for number, unit in matches)


def _provider_error(provider: str, exc: Exception) -> LLMProviderError:
    message = str(exc)
    text = message.lower()
    daily_quota = ("429" in text or "resource_exhausted" in text) and any(
        marker in text for marker in ("per day", "per_day", "perday", "daily", "requests/day"))
    if daily_quota:
        return LLMProviderError(
            f"{provider} free daily request quota is exhausted. Wait for the provider's quota reset "
            "or configure another free provider. Any completed analyses are available in the Evidence tab.",
            retryable=False, category="daily_quota_exhausted")
    rate_limited = "429" in text or "rate_limit_exceeded" in text or "resource_exhausted" in text
    if rate_limited:
        size = re.search(r"limit\s*:?\s*([\d,]+).*?requested\s*:?\s*([\d,]+)", text, re.S)
        if size and int(size[2].replace(",", "")) > int(size[1].replace(",", "")):
            return LLMProviderError(
                f"{provider} request is larger than the free token allowance for one minute. "
                "Use a smaller result/profile or a model with an adequate free token limit; waiting cannot fit this request.",
                retryable=False, category="request_too_large")
        headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
        delays = [_duration_seconds(headers.get("retry-after"))]
        # Token reset is relevant for TPM; request-reset can refer to a whole day.
        if "token" in text:
            delays.append(_duration_seconds(headers.get("x-ratelimit-reset-tokens")))
        hint = re.search(r"(?:try again|retry)\s+in\s+((?:\d+(?:\.\d+)?\s*(?:ms|s|m|h)\s*)+)", text)
        if hint:
            delays.append(_duration_seconds(hint[1]))
        delay = max((d for d in delays if d is not None), default=60)
        return LLMProviderError(
            f"{provider} temporary free-tier rate limit reached. Waiting for the allowance to reset before retrying.",
            category="rate_limited", retry_after_seconds=delay)
    return LLMProviderError(f"{provider} API call failed: {message}")


class LLMProvider(ABC):
    name: str
    last_usage: dict | None = None

    @abstractmethod
    async def complete_json(self, *, system_prompt: str, user_prompt: str, json_schema: dict, schema_name: str) -> str:
        """Return raw JSON text attempting to match json_schema. Must raise
        LLMProviderError rather than return malformed JSON on a hard
        failure — silently returning garbage is exactly what the guardrail
        layer above this exists to catch."""
        raise NotImplementedError


def _gemini_compatible_schema(value):
    """Adapt Pydantic JSON Schema for Gemini's JSON Schema API.

    Keep oneOf/$defs/additionalProperties: next-action unions and free-form
    tool parameters need them. The older OpenAPI response_schema rejects
    oneOf before a request is sent, so use response_json_schema below.
    """
    unsupported = {"discriminator", "default"}
    if isinstance(value, dict):
        adapted = {
            key: _gemini_compatible_schema(item)
            for key, item in value.items()
            if key not in unsupported and key != "const"
        }
        if "const" in value:
            adapted["enum"] = [value["const"]]
        return adapted
    if isinstance(value, list):
        return [_gemini_compatible_schema(item) for item in value]
    return value


# ============================================================================
# Mock provider — explicit offline mode, zero dependencies, network-free
# ============================================================================


def _find_first_json_object(text: str, *, required_key: str | None = None) -> dict | None:
    """Decode actual JSON, including braces inside quoted CSV headers."""
    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                parsed, _ = decoder.raw_decode(text[i:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                if required_key is None or required_key in parsed:
                    return parsed
                nested = _find_nested_object(parsed, required_key)
                if nested is not None:
                    return nested
    return None


def _find_nested_object(value: dict, required_key: str) -> dict | None:
    for nested in value.values():
        if isinstance(nested, dict):
            if required_key in nested:
                return nested
            found = _find_nested_object(nested, required_key)
            if found is not None:
                return found
        elif isinstance(nested, list):
            for item in nested:
                if isinstance(item, dict):
                    found = _find_nested_object(item, required_key)
                    if found is not None:
                        return found
    return None


def _extract_iteration(text: str) -> int:
    match = re.search(r'"?iteration"?\s*[:=]\s*(\d+)', text, re.IGNORECASE)
    return int(match.group(1)) if match else 0


def _default_for_json_type(json_type: str | None):
    return {"string": "", "integer": 0, "number": 0.0, "boolean": False, "array": [], "object": {}}.get(json_type)


class MockLLMProvider(LLMProvider):
    """Deterministic stand-in for a real LLM — see module docstring. Selected explicitly for tests,
    evaluations and offline mode; no API key or network call is needed."""

    name = "mock"

    async def complete_json(self, *, system_prompt: str, user_prompt: str, json_schema: dict, schema_name: str) -> str:
        combined = f"{system_prompt}\n{user_prompt}"
        profile = _find_first_json_object(combined, required_key="columns")

        if schema_name == "QuestionMapping":
            try:
                question = json.loads(user_prompt.splitlines()[0].removeprefix("Question: "))
            except (ValueError, IndexError):
                question = ""
            return json.dumps(self._question_mapping(profile, question))
        if schema_name == "HypothesesResponse":
            return json.dumps(self._hypotheses(profile))
        if schema_name == "AgentDecision":
            return json.dumps({"decision": self._agent_decision(profile, _extract_iteration(combined), combined)})
        if schema_name == "FinalReport":
            return json.dumps(self._final_report(combined))
        if schema_name == "CriticResponse":
            batch = _find_first_json_object(user_prompt, required_key="claims") or {}
            return json.dumps({"reviews": [{
                "claim_id": item["claim"]["id"],
                "verdict": "reject" if item["claim"].get("kind") == "cause" else "accept",
                "reason": "Demo rule rejects causal claims from observational data." if item["claim"].get("kind") == "cause"
                          else "Demo structural review: cited descriptive evidence present; not a semantic LLM review.",
            } for item in batch.get("claims", [])]})
        return json.dumps(self._empty_from_schema(json_schema))

    def _question_mapping(self, profile: dict | None, question: str = "") -> dict:
        empty = {
            "objective": "Investigate the question", "target_metric_column": None, "time_column": None,
            "comparison_period": None, "candidate_dimension_columns": [], "needs_clarification": True,
            "clarification_message": "No dataset profile was found in the prompt.",
        }
        if not profile:
            return empty
        columns = profile.get("columns", [])
        numeric = [c["name"] for c in columns if c.get("role") == "numeric_measure"]
        datetime_cols = [c["name"] for c in columns if c.get("role") == "datetime"]
        categorical = [c["name"] for c in columns if c.get("role") == "categorical_dimension"]
        numeric.sort(key=lambda name: name.lower() not in question.lower())
        categorical.sort(key=lambda name: name.lower() not in question.lower())

        if not numeric:
            return {
                **empty, "time_column": datetime_cols[0] if datetime_cols else None,
                "candidate_dimension_columns": categorical[:5],
                "clarification_message": "No numeric column in this dataset looks like the metric the question refers to.",
            }
        return {
            "objective": f"Identify drivers of change in {numeric[0]}", "target_metric_column": numeric[0],
            "time_column": datetime_cols[0] if datetime_cols else None, "comparison_period": None,
            "candidate_dimension_columns": categorical[:5], "needs_clarification": False, "clarification_message": None,
        }

    def _hypotheses(self, profile: dict | None) -> dict:
        columns = (profile or {}).get("columns", [])
        categorical = [c["name"] for c in columns if c.get("role") == "categorical_dimension"][:3] or ["an unexamined segment"]
        return {"hypotheses": [
            {"description": f"The change is concentrated in a subset of {dim}", "required_evidence": [f"group-by breakdown on {dim}"]}
            for dim in categorical
        ]}

    def _agent_decision(self, profile: dict | None, iteration: int, prompt: str) -> dict:
        columns = (profile or {}).get("columns", [])
        numeric = [c["name"] for c in columns if c.get("role") == "numeric_measure"]
        categorical = [c["name"] for c in columns if c.get("role") == "categorical_dimension"]
        dataset_id = (profile or {}).get("dataset_id")
        if not dataset_id:
            dataset_ids = re.findall(r'"dataset_id"\s*:\s*"([^"]+)"', prompt)
            dataset_id = next((value for value in dataset_ids if value != "unknown"), "unknown")

        if not numeric or dataset_id == "unknown":
            return {"type": "final", "reasoning": "The available profile is insufficient for another valid scripted action."}

        state = _find_first_json_object(prompt, required_key="observations") or {}
        objective = state.get("objective", {})
        numeric.sort(key=lambda name: name != objective.get("target_metric_column"))
        preferred = objective.get("candidate_dimension_columns", [])
        categorical.sort(key=lambda name: preferred.index(name) if name in preferred else len(preferred))
        observations = state.get("observations", [])
        if not categorical and not observations:
            metric = numeric[0].replace('"', '""')
            return {"type": "tool_call", "reasoning": "Demo policy: calculate a descriptive mean.",
                    "tool_name": "run_sql", "tool_parameters": {"dataset_id": dataset_id,
                    "query": f'SELECT AVG("{metric}") AS mean, COUNT(*) AS n FROM "dataset_{dataset_id}"'}}
        for dimension in categorical[:2]:
            done = any(o.get("parameters", {}).get("parameters", {}).get("group_col") == dimension for o in observations)
            if not done:
                return {"type": "tool_call", "reasoning": f"Demo policy: compare the measured values across {dimension}.",
                        "tool_name": "run_analysis", "tool_parameters": {"tool_name": "compare_groups", "parameters": {
                            "dataset_id": dataset_id, "metric_col": numeric[0], "group_col": dimension}},
                        "target_hypothesis_ids": ["h1"]}
        return {"type": "final", "reasoning": "Demo policy has finished its descriptive comparisons; causal explanations remain untested."}

    def _final_report(self, combined: str) -> dict:
        state = _find_first_json_object(combined, required_key="observations") or {}
        claims = []
        for observation in state.get("observations", []):
            data = observation.get("data") or {}
            groups = data.get("groups", [])
            if observation.get("success") and data.get("rows"):
                rows = data["rows"]
                if isinstance(rows[0], list):
                    rows = [dict(zip(data["columns"], row)) for row in rows]
                claims.append({"claim": "Observed aggregate result: " + json.dumps(rows),
                               "evidence_ids": [observation["step_id"]], "kind": "observation"})
            if observation.get("success") and len(groups) >= 2:
                first, last = groups[0], groups[-1]
                metric, dimension = data.get("metric_column"), data.get("group_column")
                claims.append({"claim": f"Mean {metric} by {dimension}: {first['group']} = {first['mean']:.2f} (n={first['n']}), "
                                        f"{last['group']} = {last['mean']:.2f} (n={last['n']}). This is a descriptive comparison.",
                               "evidence_ids": [observation["step_id"]], "kind": "association", "factor": dimension})
        return {"question": state.get("question", "Dataset question"), "supporting_evidence": claims,
                "limitations": ["Demo mode uses a deterministic comparison policy, not LLM reasoning.",
                                "Only selected dimensions were compared; time effects and confounding were not tested."]}

    @staticmethod
    def _empty_from_schema(json_schema: dict) -> dict:
        required, props = json_schema.get("required", []), json_schema.get("properties", {})
        return {key: _default_for_json_type(props.get(key, {}).get("type")) for key in required}


# ============================================================================
# Gemini — primary real provider
#
# Uses the `google-genai` SDK (`from google import genai`) against the
# STABLE generateContent API, not the newer Beta "Interactions API".
# response_json_schema accepts a plain JSON Schema dict, keeping this provider
# schema-agnostic like the others.
#
# MODEL NAMES ON THE FREE TIER CHANGE EVERY FEW MONTHS — not hypothetical,
# it happened once already while this file was being written
# (gemini-2.5-flash, still in most tutorials, is being retired).
# gemini-3-flash-preview (this file's default) is current as of this
# build; check https://ai.google.dev/gemini-api/docs/pricing before
# relying on it and set GEMINI_MODEL in .env if it's moved on again.
# ============================================================================


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, max_output_tokens: int = 2048, timeout_seconds: float = 25):
        if not api_key:
            raise LLMProviderError("GEMINI_API_KEY is not set.")
        try:
            from google import genai
        except ImportError as exc:
            raise LLMProviderError("The 'google-genai' package isn't installed. Run: pip install google-genai") from exc
        self._client = genai.Client(api_key=api_key, http_options={"timeout": round(timeout_seconds*1000),"retry_options":{"attempts":1}})
        self._model = model
        self._max_output_tokens = max_output_tokens

    async def complete_json(self, *, system_prompt: str, user_prompt: str, json_schema: dict, schema_name: str) -> str:
        self.last_usage = None
        config = {"response_mime_type":"application/json","response_json_schema":_gemini_compatible_schema(json_schema),
                  "max_output_tokens":getattr(self,"_max_output_tokens",2048)}
        if self._model.startswith("gemini-3"):
            config["thinking_config"] = {"thinking_level":"low"}
        try:
            # google-genai's client is synchronous; run off-thread so this
            # provider is awaitable like the others.
            response = await asyncio.to_thread(
                self._client.models.generate_content,
                model=self._model,
                contents=f"{system_prompt}\n\n{user_prompt}",
                config=config,
            )
        except Exception as exc:
            # Deliberately broad — without a live account to verify
            # google-genai's exact exception hierarchy, catching narrowly
            # risks letting real failures crash the agent loop uncaught.
            raise _provider_error("Gemini", exc) from exc

        if not response.text:
            raise LLMProviderError("Gemini returned an empty response (commonly means content-filtered).")
        usage = getattr(response,"usage_metadata",None)
        if usage:
            self.last_usage = {"input_tokens":getattr(usage,"prompt_token_count",0) or 0,
                               "output_tokens":(getattr(usage,"candidates_token_count",0) or 0)+(getattr(usage,"thoughts_token_count",0) or 0)}
        return response.text


# ============================================================================
# Groq — primary provider, with Gemini fallback in the client
#
# OpenAI-compatible API; the official `groq` package mirrors `openai`'s
# client design. Uses "strict": false (best-effort) structured output
# rather than Groq's constrained-decoding strict mode, because strict mode
# requires every schema field to be `required` and our schemas have
# genuinely optional fields (e.g. QuestionMapping.comparison_period). Not a
# gap: app/llm_client.py Pydantic-validates every provider's output the
# same way regardless of which mode produced it.
# ============================================================================


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str, max_completion_tokens: int = 2048, reasoning_effort: str = "low"):
        if not api_key:
            raise LLMProviderError("GROQ_API_KEY is not set.")
        try:
            from groq import Groq
        except ImportError as exc:
            raise LLMProviderError("The 'groq' package isn't installed. Run: pip install groq") from exc
        self._client = Groq(api_key=api_key, timeout=12, max_retries=0)
        self._model = model
        self._max_completion_tokens = max_completion_tokens
        self._reasoning_effort = reasoning_effort

    async def complete_json(self, *, system_prompt: str, user_prompt: str, json_schema: dict, schema_name: str) -> str:
        self.last_usage = None
        try:
            options = {"max_completion_tokens": self._max_completion_tokens, "tool_choice": "none"}
            if self._model.startswith("openai/gpt-oss"):
                options.update(reasoning_effort=self._reasoning_effort, include_reasoning=False)
            response = await asyncio.to_thread(
                self._client.chat.completions.create,
                model=self._model,
                messages=[
                    {"role": "system", "content": f"{system_prompt}\nReturn only JSON matching this schema: {dumps(compact_schema(json_schema))}\nDo not call native tools; describe the next action in JSON."},
                    {"role": "user", "content": user_prompt},
                ],
                # Some Groq-hosted reasoning models emit native tool calls even
                # when the application is using structured JSON, so use the
                # provider's simpler JSON mode and validate with Pydantic below.
                response_format={"type": "json_object"},
                **options,
            )
        except Exception as exc:
            raise _provider_error("Groq", exc) from exc

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise LLMProviderError("Groq returned an empty response.")
        if response.usage:
            self.last_usage = {"input_tokens": response.usage.prompt_tokens or 0,
                               "output_tokens": response.usage.completion_tokens or 0}
        return content
