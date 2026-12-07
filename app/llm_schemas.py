"""
Every shape of structured output the LLM is ever asked to produce, in one
place. Nothing in this file talks to a network — it's pure schema, imported
by both the LLM layer (which validates raw JSON against these) and the
agent layer (which consumes the validated objects).
"""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator

WORKFLOW_VERSION = "groq-gemini-v6.0"

# --------------------------------------------------------------------------
# Step 1: map the user's question onto the dataset's actual columns
# --------------------------------------------------------------------------

class ComparisonPeriod(BaseModel):
    a: str
    b: str


class QuestionMapping(BaseModel):
    objective: str = "Investigate the dataset question"
    target_metric_column: str | None = Field(
        default=None, description="The numeric column the question is actually about, or null if none fits."
    )
    time_column: str | None = None
    comparison_period: ComparisonPeriod | None = None
    candidate_dimension_columns: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_message: str | None = Field(
        default=None, description="Set only when needs_clarification is true."
    )


# --------------------------------------------------------------------------
# Hypothesis generation
# --------------------------------------------------------------------------

class HypothesisDraft(BaseModel):
    description: str
    required_evidence: list[str] = Field(default_factory=list)


class HypothesesResponse(BaseModel):
    hypotheses: list[HypothesisDraft]


# --------------------------------------------------------------------------
# The per-iteration planner decision: call a tool, or stop
# --------------------------------------------------------------------------

class ToolCallDecision(BaseModel):
    type: Literal["tool_call"] = "tool_call"
    reasoning: str = Field(default="Gather evidence for the current hypothesis.", description="One or two sentences: why this action, right now.")
    tool_name: str
    tool_parameters: dict = Field(default_factory=dict)
    target_hypothesis_ids: list[str] = Field(default_factory=list)
    expected_information_gain: float = Field(
        default=0.5, ge=0, le=1, description="0-1 self-estimate of how much this call will narrow things down."
    )


class FinalDecision(BaseModel):
    type: Literal["final"] = "final"
    reasoning: str = Field(description="Why the evidence gathered so far is enough to stop.")


class HypothesisRevision(BaseModel):
    hypothesis_id: str
    status: Literal["open", "supported", "refuted"]
    description: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    reason: str


class ReviseDecision(BaseModel):
    type: Literal["revise"] = "revise"
    reasoning: str
    revisions: list[HypothesisRevision] = Field(min_length=1, max_length=8)


# A discriminated-union helper for the one place we need to parse "either
# shape" from raw JSON without already knowing which one it is.
class AgentDecisionEnvelope(BaseModel):
    decision: ToolCallDecision | FinalDecision | ReviseDecision = Field(discriminator="type")

    @model_validator(mode="before")
    @classmethod
    def accept_flat_tool_decision(cls, data):
        # Some providers return the decision object without the envelope.
        if isinstance(data, dict) and "decision" not in data and ("type" in data or "tool_name" in data):
            data = {"decision": data}
        if isinstance(data, dict) and isinstance(data.get("decision"), dict):
            decision = dict(data["decision"])
            if "tool_name" in decision:
                decision.setdefault("type", "tool_call")
                data["decision"] = decision
        return data


# --------------------------------------------------------------------------
# Final report — the causality guardrail
# lives in the schema itself: Observed/Association/Causality are separate
# fields, not prose the model can blur together.
# --------------------------------------------------------------------------

class EvidenceItem(BaseModel):
    category: str = ""
    id: str = ""
    claim: str
    evidence_ids: list[str] = Field(default_factory=list)
    kind: Literal["observation", "association", "cause"] = "observation"
    factor: str | None = None
    tool: str = ""
    result: str = ""
    hypothesis_id: str = ""


class DraftClaim(BaseModel):
    claim: str
    evidence_ids: list[str]
    kind: Literal["observation", "association", "cause"] = "observation"
    factor: str | None = None


class ReportDraft(BaseModel):
    """The model generates claims, not duplicate display fields or trace copies."""
    supporting_evidence: list[DraftClaim] = Field(default_factory=list, max_length=5)
    limitations: list[str] = Field(default_factory=list, max_length=5)


class FinalReport(BaseModel):
    question: str
    workflow_version: str = WORKFLOW_VERSION
    answer_status: str = "answered"
    answer_sentences: list[dict] = Field(default_factory=list)
    answer_details: list[dict] = Field(default_factory=list)
    answer_source: str = "local"
    calculation_validation: dict = Field(default_factory=dict)
    analysis_notes: list[str] = Field(default_factory=list)
    analysis_scope: dict = Field(default_factory=dict)
    ai_status: str = "local_only"
    ai_usage: dict[str,str] = Field(default_factory=dict)
    ai_note: str = ""
    measurements: list[dict] = Field(default_factory=list)
    reviewed_evidence: list[EvidenceItem] = Field(default_factory=list)
    cached: bool = False
    confirmed_findings: list[str] = Field(default_factory=list, description="Observed: raw numbers, not interpretation.")
    supporting_evidence: list[EvidenceItem] = Field(default_factory=list)
    rejected_hypotheses: list[str] = Field(default_factory=list)
    uncertain_hypotheses: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(
        default_factory=list,
        description="Must include a correlation-vs-causation caveat whenever the evidence is only correlational.",
    )
    answer: str = ""
    confidence: Literal["low", "moderate"] = "low"
    conclusion: Literal["evidence_found", "inconclusive"] = "inconclusive"
    ranked_causes: list[EvidenceItem] = Field(default_factory=list)
    queries: list[dict] = Field(default_factory=list)
    critic_reviews: list[dict] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Hypothesis / Observation — the LLM produces and consumes these directly,
# so they live with the other shared schemas.
# --------------------------------------------------------------------------

class Hypothesis(BaseModel):
    id: str
    description: str
    status: Literal["open", "supported", "refuted"] = "open"
    confidence: float = Field(default=0.5, ge=0, le=1)
    required_evidence: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    reason: str = "Not yet tested."


class Observation(BaseModel):
    step_id: str = ""
    tool: str
    parameters: dict
    result_summary: str
    success: bool = True
    data: dict | list | None = None
    truncated: bool = False
    hypothesis_ids: list[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
