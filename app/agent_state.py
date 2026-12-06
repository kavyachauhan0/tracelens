"""Explicit investigation state. Tool execution success is not hypothesis support."""

from typing import Literal

from pydantic import BaseModel, Field

from app.llm_schemas import Hypothesis, Observation

class InvestigationState(BaseModel):
    investigation_id: str
    dataset_id: str
    question: str
    objective: dict = Field(default_factory=dict)  # QuestionMapping.model_dump()
    dataset_profile: dict = Field(default_factory=dict)  # DatasetProfile.to_llm_json()
    related_profiles: list[dict] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    observations: list[Observation] = Field(default_factory=list)
    completed_actions: list[dict] = Field(default_factory=list)
    iteration: int = 0
    status: Literal["running", "finished", "failed", "budget_exceeded"] = "running"
    final_report: dict | None = None
    feedback: list[dict] = Field(default_factory=list)
    tool_errors: int = 0
    critic_rounds: int = 0
    finish_reason: str = ""

    def find_hypothesis(self, hypothesis_id: str) -> Hypothesis | None:
        return next((h for h in self.hypotheses if h.id == hypothesis_id), None)

    def is_duplicate_action(self, tool_name: str, parameters: dict) -> bool:
        return {"tool": tool_name, "parameters": parameters} in self.completed_actions

    def record_action(self, tool_name: str, parameters: dict) -> None:
        self.completed_actions.append({"tool": tool_name, "parameters": parameters})


def update_hypotheses(hypotheses: list[Hypothesis], observation: Observation) -> list[Hypothesis]:
    # Kept as a compatibility hook. Revisions require an explicit, cited
    # planner decision; neither a syntax error nor a successful plot is proof.
    return hypotheses
