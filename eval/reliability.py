"""Offline arithmetic and quota-failure evaluation: python -m eval.reliability."""
import asyncio
import csv
import json
import math
from pathlib import Path
import statistics

from app.agent_engine import AgentLoop, Planner
from app.config import Settings
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.llm_providers import LLMProvider, LLMProviderError
from app.provider_health import _cooldowns
from app.tools import ToolContext, build_default_registry


class QuotaExceeded(LLMProvider):
    name = "groq"

    async def complete_json(self, **kwargs):
        raise LLMProviderError("Injected daily quota exhaustion", retryable=False, category="daily_quota_exhausted")


async def main():
    output = Path("eval/results/question-answer-reliability")
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for name in ("ecommerce_orders", "support_tickets", "student_grades", "subscription_churn", "website_traffic"):
        for mode in ("local", "quota_exhausted"):
            settings = Settings(_env_file=None, llm_provider="groq", cache_enabled=False,
                trace_dir=output/"traces", sandbox_dir=output/"sandbox")
            store = DatasetStore()
            try:
                path = Path("sample_data") / f"{name}.csv"
                store.load_csv("evaluation", path)
                _cooldowns.clear()
                planner = Planner(LLMClient(settings, primary=QuotaExceeded())) if mode == "quota_exhausted" else None
                loop = AgentLoop(planner, build_default_registry(), settings)
                events = [e async for e in loop.run("evaluation", "Summarise the available measure across groups", ToolContext(store, settings))]
                final = events[-1]
                measurement = final["report"]["measurements"][0]
                metric = final["report"]["analysis_scope"]["metric"]
                with path.open(encoding="utf-8") as source:
                    raw = list(csv.DictReader(source))
                values = [float(r[metric]) for r in raw if r[metric] and math.isfinite(float(r[metric]))]
                expected = statistics.mean(values)
                actual = measurement["rows"][0]["mean"]
                passed = final["status"] == "finished" and math.isclose(actual, expected, rel_tol=1e-10) and final["metrics"]["tool_errors"] == 0
                results.append({"schema": name, "mode": mode, "passed": passed, "metric": metric,
                    "expected_mean": expected, "actual_mean": actual, "valid_n": len(values),
                    "ai_status": final["report"]["ai_status"], "provider_attempts": final["metrics"]["llm_calls"]})
            finally:
                store.con.close()
    _cooldowns.clear()
    (output/"results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    lines = ["# Bounded workflow reliability evaluation", "", "Offline checks with actual CSV calculations and injected quota failures. No real API calls.", "",
        "| Schema | Mode | Mean matches independent Python calculation | Provider attempts |", "|---|---|---|---|"]
    lines += [f"| {r['schema']} | {r['mode']} | {r['passed']} | {r['provider_attempts']} |" for r in results]
    lines += ["", "This measures arithmetic correctness and graceful quota failure on five bundled schemas. It does not measure general reasoning accuracy, causal identification, or hosting uptime."]
    (output/"results.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(json.dumps({"passed":sum(r["passed"] for r in results), "runs":len(results), "real_api_calls":0}))
    if not all(r["passed"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
