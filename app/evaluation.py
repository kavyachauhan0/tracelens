"""
Evaluation harness. Run with: python -m app.evaluation

5 scenarios reusing sample_data/*.csv paired with a question and simple
ground-truth keywords, run through the real agent loop (mock provider by
default — never burns real API quota), scored with a few simple, honestly
-labeled proxy metrics, written to docs/evaluation.md.

With the mock provider, `root_cause_keyword_match` will typically be low by
design — it follows a fixed scripted sequence and doesn't reason about the
data. Re-run with LLM_PROVIDER=gemini for a meaningful accuracy number.
"""

import asyncio
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.agent_engine import AgentLoop, Planner
from app.config import get_settings
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.tools import ToolContext, build_default_registry

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"
DOCS_PATH = Path(__file__).resolve().parent.parent / "docs" / "evaluation.md"


# ============================================================================
# Scenarios
# ============================================================================


@dataclass
class EvalScenario:
    name: str
    dataset_path: Path
    question: str
    ground_truth_keywords: list[str]


SCENARIOS = [
    EvalScenario("ecommerce_orders", SAMPLE_DIR / "ecommerce_orders.csv", "Why are some regions returning more orders than others?", ["region", "return"]),
    EvalScenario("support_tickets", SAMPLE_DIR / "support_tickets.csv", "Why do some tickets take longer to resolve than others?", ["priority", "resolution"]),
    EvalScenario("student_grades", SAMPLE_DIR / "student_grades.csv", "Why do some students score higher than others?", ["study_hours", "attendance"]),
    EvalScenario("subscription_churn", SAMPLE_DIR / "subscription_churn.csv", "Why is churn higher in some countries than others?", ["country", "churn"]),
    EvalScenario("website_traffic", SAMPLE_DIR / "website_traffic.csv", "Why did traffic dip in July?", ["traffic", "visitor"]),
]


# ============================================================================
# Metrics — simple, explainable proxies, not a claim of deep semantic eval
# ============================================================================


def valid_tool_call_rate(events: list[dict]) -> float:
    results = [e for e in events if e.get("event") == "TOOL_RESULT"]
    return sum(1 for e in results if e.get("success")) / len(results) if results else 0.0


def avg_tool_calls(all_events: list[list[dict]]) -> float:
    counts = [len([e for e in events if e.get("event") == "TOOL_CALL"]) for events in all_events]
    return sum(counts) / len(counts) if counts else 0.0


def evidence_grounding_rate(report: dict | None) -> float:
    """Fraction of confirmed_findings sharing at least one significant word
    with some piece of supporting_evidence — a simple word-overlap proxy,
    not deep semantic grounding."""
    if not report or not report.get("confirmed_findings"):
        return 0.0
    evidence_text = " ".join(e.get("result", "") + " " + e.get("claim", "") for e in report.get("supporting_evidence", [])).lower()
    grounded = sum(1 for f in report["confirmed_findings"] if any(w in evidence_text for w in f.lower().split() if len(w) > 4))
    return grounded / len(report["confirmed_findings"])


def root_cause_keyword_match(report: dict | None, ground_truth_keywords: list[str]) -> bool:
    if not report:
        return False
    text = " ".join(report.get("confirmed_findings", [])).lower()
    return any(kw in text for kw in ground_truth_keywords)


# ============================================================================
# CLI runner
# ============================================================================


async def run_scenario(scenario: EvalScenario, settings) -> list[dict]:
    store = DatasetStore(":memory:")
    store.load_csv(scenario.name, scenario.dataset_path)
    context = ToolContext(store=store, settings=settings)
    loop = AgentLoop(planner=Planner(LLMClient(settings)), registry=build_default_registry(), settings=settings)
    return [e async for e in loop.run(scenario.name, scenario.question, context, investigation_id=str(uuid.uuid4()))]


async def main() -> None:
    settings = get_settings()
    rows, all_events = [], []

    for scenario in SCENARIOS:
        events = await run_scenario(scenario, settings)
        all_events.append(events)
        final = events[-1]
        report = final.get("report")
        rows.append({
            "scenario": scenario.name,
            "status": final.get("status"),
            "tool_calls": len([e for e in events if e.get("event") == "TOOL_CALL"]),
            "valid_tool_call_rate": round(valid_tool_call_rate(events), 2),
            "evidence_grounding_rate": round(evidence_grounding_rate(report), 2),
            "root_cause_keyword_match": root_cause_keyword_match(report, scenario.ground_truth_keywords),
        })

    write_report(rows, all_events, settings)


def write_report(rows: list[dict], all_events: list[list[dict]], settings) -> None:
    lines = [
        "# Evaluation results", "",
        f"Provider: `{settings.llm_provider}`.", "",
        "With the mock provider, `root_cause_keyword_match` will typically be low/near-zero "
        "by design — it follows a fixed scripted sequence and doesn't reason about the actual "
        "data. Re-run with `LLM_PROVIDER=gemini` (a real API key set) for a meaningful accuracy number.",
        "",
        "| Scenario | Status | Tool calls | Valid tool-call rate | Evidence grounding | Root-cause keyword match |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['scenario']} | {r['status']} | {r['tool_calls']} | {r['valid_tool_call_rate']} | {r['evidence_grounding_rate']} | {r['root_cause_keyword_match']} |")
    lines.append("")
    lines.append(f"Average tool calls per investigation: {round(avg_tool_calls(all_events), 2)}")

    DOCS_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOCS_PATH.write_text("\n".join(lines) + "\n")
    print(f"Wrote {DOCS_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
