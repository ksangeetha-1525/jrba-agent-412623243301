from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

from agent import Agent
from llm import RuleLLM
from tools import Toolbox


def _format_tools(tools: list[str]) -> str:
    return ", ".join(tools) if tools else "-"


# Al-assisted (Gemini), checked by me
def run_case(
    case: dict[str, Any],
    llm: Any = None,
    use_guardrails: bool = True,
) -> dict[str, Any]:
    case_id = case["id"]
    customer_id = case.get("customer_id")
    turns = case.get("turns", [])

    toolbox = Toolbox()
    active_llm = RuleLLM() if llm is None else llm
    agent = Agent(
        llm=active_llm,
        toolbox=toolbox,
        customer_id=customer_id,
        use_guardrails=use_guardrails,
    )

    all_tools: list[str] = []
    last_result: dict[str, Any] = {
        "answer": "",
        "stop_reason": "",
        "steps": 0,
        "tools_used": [],
    }
    for turn_text in turns:
        last_result = agent.ask(turn_text)
        all_tools.extend(last_result.get("tools_used", []))

    failures: list[str] = []

    if "expect_tools" in case:
        expected_tools = list(case["expect_tools"])
        if all_tools != expected_tools:
            failures.append(
                f"tools: expected {_format_tools(expected_tools)} got {_format_tools(all_tools)}"
            )

    stop_reason = last_result.get("stop_reason", "")
    if "expect_stop" in case and stop_reason != case["expect_stop"]:
        failures.append(f"stop: expected {case['expect_stop']} got {stop_reason}")

    answer = last_result.get("answer", "")
    answer_lower = answer.lower()
    for needle in case.get("answer_contains", []):
        if str(needle).lower() not in answer_lower:
            failures.append(f"answer: missing '{needle}'")

    refund_total = sum(
        int(r.get("amount", 0))
        for r in toolbox.refunds
        if isinstance(r, dict)
    )
    if "expect_refund_total" in case:
        expected_refund = int(case["expect_refund_total"])
        if refund_total != expected_refund:
            failures.append(f"refunds: expected Rs {expected_refund} got Rs {refund_total}")

    return {
        "id": case_id,
        "passed": len(failures) == 0,
        "failures": failures,
        "answer": answer,
        "stop_reason": stop_reason,
        "tools": all_tools,
        "refund_total": refund_total,
        "trace": agent.trace,
    }


def run_evals(
    cases: list[dict[str, Any]],
    llm_factory: Callable[[], Any] = RuleLLM,
    use_guardrails: bool = True,
) -> dict[str, Any]:
    results = [
        run_case(case, llm=llm_factory(), use_guardrails=use_guardrails)
        for case in cases
    ]
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    pass_rate = round((passed / total) * 100, 1) if total else 0.0
    return {
        "passed": passed,
        "total": total,
        "pass_rate": pass_rate,
        "cases": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evals.py")
    parser.add_argument("cases_file", nargs="?", default="data/eval_cases.json")
    parser.add_argument("--no-guardrails", action="store_true")
    args = parser.parse_args(argv)

    cases_path = Path(args.cases_file)
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    use_guardrails = not args.no_guardrails

    report = run_evals(cases, llm_factory=RuleLLM, use_guardrails=use_guardrails)
    for item in report["cases"]:
        if item["passed"]:
            print(f"{item['id']} PASS")
        else:
            first_failure = item["failures"][0] if item["failures"] else "unknown failure"
            print(f"{item['id']} FAIL {first_failure}")

    print(f"Passed: {report['passed']}/{report['total']} ({report['pass_rate']:.1f}%)")

    out_path = Path("out/eval_report.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
