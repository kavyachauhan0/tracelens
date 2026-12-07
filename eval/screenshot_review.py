"""Reproduce all nine screenshot questions. --live opts in to configured API quota."""
import asyncio
from eval.release_review import main,verify
from eval.screenshot_cases import CASES


def verify_screenshot(case,report,raw):
    failures=verify(case,report,raw)
    failures.extend("Missing answer coverage: "+value for value in case["required"] if value not in report["answer"])
    if not case.get("status"):
        if report["answer_source"]!="computed": failures.append("Answer was not calculated")
        if report["calculation_validation"].get("status")!="passed": failures.append("Arithmetic validation failed")
    if case["id"]=="students_factors":
        factors={r["factor"] for m in report["measurements"] if m["operation"]=="associations" for r in m["rows"]}
        if factors!={"study_hours_per_week","attendance_percentage"}: failures.append("Requested factor selection was not respected")
    return failures


if __name__=="__main__":
    asyncio.run(main(CASES,"explained-answer-review",verify_screenshot))
