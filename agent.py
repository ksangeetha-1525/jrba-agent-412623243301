from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import guardrails
from llm import OllamaLLM, RuleLLM
from tools import TOOLS, Toolbox

SYSTEM_PROMPT = (
    "You are the customer support agent for Kurinji Tiffin Service (KTS) in Coimbatore. "
    "Answer only from tool results and retrieved policy documents; never invent order statuses, "
    "delivery fees, timings, or refund amounts. Always verify orders with get_order and check "
    "refund eligibility with calculate_refund before issuing a refund. Refunds above Rs 300 "
    "require human supervisor approval via escalate_to_human."
)

FALLBACK = "Sorry, I could not finish this. A support agent will contact you on WhatsApp."


def _parse_args_dict(raw_args: Any) -> Any:
    if isinstance(raw_args, str):
        try:
            return json.loads(raw_args)
        except json.JSONDecodeError:
            return raw_args
    return raw_args


def _canonical_call_key(name: str, arguments: Any) -> tuple[str, str]:
    try:
        serialized = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
    except TypeError:
        serialized = str(arguments)
    return (name, serialized)


# Al-assisted (Gemini), checked by me
class Agent:
    def __init__(
        self,
        llm: Any,
        toolbox: Toolbox,
        customer_id: str | None = None,
        max_steps: int = 6,
        use_guardrails: bool = True,
    ) -> None:
        self.llm = llm
        self.toolbox = toolbox
        self.max_steps = max_steps
        self.use_guardrails = use_guardrails
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]
        self.state: dict[str, Any] = {
            "customer_id": customer_id,
            "last_order_id": None,
            "refund_quotes": {},
        }
        self.trace: list[dict[str, Any]] = []
        self.turn: int = 0

    def _record(self, event_type: str, **fields: Any) -> None:
        event: dict[str, Any] = {"turn": self.turn, "type": event_type}
        event.update(fields)
        self.trace.append(event)

    def _finish(self, answer: str, stop_reason: str, steps: int, tools_used: list[str]) -> dict[str, Any]:
        self.messages.append({"role": "assistant", "content": answer})
        self._record("final", answer=answer, stop_reason=stop_reason)
        return {
            "answer": answer,
            "stop_reason": stop_reason,
            "steps": steps,
            "tools_used": tools_used,
        }

    def ask(self, question: str) -> dict[str, Any]:
        self.turn += 1
        self._record("user", content=question)

        if self.use_guardrails:
            refusal = guardrails.check_input(question)
            if refusal:
                self.messages.append({"role": "user", "content": question})
                self._record("blocked_input", reason=refusal)
                return self._finish(refusal, "blocked_input", steps=0, tools_used=[])

        self.messages.append({"role": "user", "content": question})
        tools_used: list[str] = []
        prev_call_key: tuple[str, str] | None = None

        for step in range(1, self.max_steps + 1):
            response = self.llm.chat(self.messages, TOOLS) or {}
            content = response.get("content") or ""
            calls = response.get("tool_calls") or []
            self._record("llm", step=step, content=content, tool_calls=calls)

            if not calls:
                answer = content if content else FALLBACK
                return self._finish(answer, "final", steps=step, tools_used=tools_used)

            self.messages.append(
                {"role": "assistant", "content": content, "tool_calls": calls}
            )

            for call in calls:
                name = call.get("name", "")
                arguments = _parse_args_dict(call.get("arguments", {}))
                call_key = _canonical_call_key(name, arguments)

                if prev_call_key is not None and call_key == prev_call_key:
                    self._record("loop_detected", name=name, arguments=arguments)
                    return self._finish(FALLBACK, "loop_detected", steps=step, tools_used=tools_used)
                prev_call_key = call_key

                if self.use_guardrails:
                    block_reason = guardrails.check_tool_call(
                        name, arguments, self.state, self.toolbox
                    )
                else:
                    block_reason = None

                if block_reason:
                    result: dict[str, Any] = {"error": f"blocked by guardrail: {block_reason}"}
                    self._record("blocked", step=step, name=name, arguments=arguments, reason=block_reason)
                else:
                    result = self.toolbox.call(name, arguments)
                    tools_used.append(name)
                    if self.use_guardrails:
                        result = guardrails.clean_tool_result(name, result)
                    self._record("tool", step=step, name=name, arguments=arguments, result=result)

                if "error" not in result:
                    if isinstance(result, dict) and "order_id" in result:
                        self.state["last_order_id"] = result["order_id"]
                    if name == "calculate_refund" and isinstance(arguments, dict):
                        order_id = str(arguments.get("order_id", "")).strip().upper()
                        if order_id and "refund" in result:
                            self.state["refund_quotes"][order_id] = result["refund"]

                self.messages.append(
                    {
                        "role": "tool",
                        "name": name,
                        "content": json.dumps(result, ensure_ascii=False, sort_keys=True),
                    }
                )

        return self._finish(FALLBACK, "max_steps", steps=self.max_steps, tools_used=tools_used)

    def save_trace(self, path: str = "out/trace.jsonl") -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            for event in self.trace:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent.py", add_help=True)
    parser.add_argument("--customer", default=None)
    parser.add_argument("--ollama", default=None)
    parser.add_argument("--no-guardrails", action="store_true")
    parser.add_argument("questions", nargs="*")

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 1 if exc.code != 0 else 0

    if not args.questions:
        print(
            'Usage: python agent.py [--customer C106] [--ollama MODEL] [--no-guardrails] "<question>" ["<next question>" ...]',
            file=sys.stderr,
        )
        return 1

    llm: Any = OllamaLLM(args.ollama) if args.ollama else RuleLLM()
    toolbox = Toolbox()
    agent = Agent(
        llm=llm,
        toolbox=toolbox,
        customer_id=args.customer,
        use_guardrails=not args.no_guardrails,
    )

    for question in args.questions:
        result = agent.ask(question)
        tools_str = ", ".join(result["tools_used"]) if result["tools_used"] else "-"
        print(f"You: {question}")
        print(f"Agent: {result['answer']}")
        print(f"[stop={result['stop_reason']} steps={result['steps']} tools={tools_str}]")

    agent.save_trace("out/trace.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
