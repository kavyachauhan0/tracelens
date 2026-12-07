"""One opt-in live investigation, rather than a quota-heavy full ablation.

Run from the project root: python -m scripts.check_live --allow-network
Uses the configured provider and sample CSV; outputs actual trace/metrics.
"""
import argparse
import asyncio
import json
from pathlib import Path
import time

from app.agent_engine import AgentLoop, Planner
from app.bounded_workflow import bounded_settings
from app.config import Settings
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.tools import ToolContext, build_default_registry


async def check(args):
    if not args.allow_network:
        raise SystemExit("Add --allow-network to use your configured provider's quota for one investigation.")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    settings = Settings(trace_dir=output / "traces", sandbox_dir=output / "sandbox", plot_dir=output / "plots", cache_enabled=False)
    if args.provider:
        # Isolate this provider when explicitly checking its live connection.
        settings = settings.model_copy(update={"llm_provider": args.provider,
            "gemini_fallback_enabled": False, "groq_fallback_enabled": False,
            "critic_provider": None, "critic_model": None})
    store = DatasetStore()
    started = time.monotonic()
    try:
        store.load_csv("live_check", args.dataset)
        client = LLMClient(bounded_settings(settings))
        def show_provider_event(event):
            print(json.dumps(event), flush=True)
        client.event_callbacks.append(show_provider_event)
        loop = AgentLoop(Planner(client), build_default_registry(), settings)
        final = None
        async for event in loop.run("live_check", args.question,
                                    ToolContext(store, settings, allowed_dataset_ids=["live_check"])):
            if event["event"] in {"TOOL_CALL", "TOOL_RESULT", "CRITIC_REVIEW", "REPORT_STARTED"}:
                print(json.dumps({key: event[key] for key in ("event", "step_id", "tool", "success", "summary", "reviews") if key in event}), flush=True)
            if event["event"] == "FINISHED":
                final = event
        summary = {"provider": settings.llm_provider,
                   "model": settings.groq_model if settings.llm_provider == "groq" else settings.gemini_model,
                   "question": args.question, "dataset": str(args.dataset),
                   "status": final["status"], "reason": final["reason"],
                   "metrics": final["metrics"], "report": final["report"],
                   "seconds": round(time.monotonic() - started, 2)}
        summary["ai_verified"] = bool(summary["report"].get("ai_usage", {}).get("critic")
            and summary["report"]["ai_status"] == "reviewed"
            and not summary["report"].get("cached")
            and any(request.get("schema") == "CriticResponse" and request.get("success")
                    for request in summary["metrics"].get("requests", [])))
        text = json.dumps(summary, indent=2)
        for key in (settings.groq_api_key, settings.gemini_api_key):
            if key:
                text = text.replace(key, "[REDACTED]")
        (output / "summary.json").write_text(text, encoding="utf-8")
        print(json.dumps({"status": summary["status"], "reason": summary["reason"],
                          "ai_verified": summary["ai_verified"], "completed_roles": summary["report"].get("ai_usage", {}),
                          "answer": summary["report"]["answer"], "claims": len(summary["report"]["supporting_evidence"]),
                          "metrics": summary["metrics"], "seconds": summary["seconds"]}), flush=True)
        passed = final["status"] == "finished" and bool(final["report"]["supporting_evidence"])
        return 0 if passed and (not args.require_ai or summary["ai_verified"]) else 1
    finally:
        store.con.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--provider", choices=["groq", "gemini"], help="Test one provider with fallback disabled; does not edit .env.")
    parser.add_argument("--require-ai", action="store_true", help="Fail unless a real AI critic completed successfully.")
    parser.add_argument("--dataset", type=Path, default=Path("sample_data/ecommerce_orders.csv"))
    parser.add_argument("--question", default="How does total_amount vary by region, and could order mix explain the difference?")
    parser.add_argument("--output", default="data/evaluations/live-check")
    raise SystemExit(asyncio.run(check(parser.parse_args())))


if __name__ == "__main__":
    main()
