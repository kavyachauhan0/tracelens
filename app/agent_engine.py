"""Entry point for the bounded investigator and independent critic workflow.

The orchestration lives in bounded_workflow.py; validated calculations live
in analytics.py. The previous open-ended loop is preserved in Git history.
"""
from dataclasses import dataclass

from app.bounded_workflow import AgentLoop
from app.llm_client import LLMClient


@dataclass
class Planner:
    llm: LLMClient
