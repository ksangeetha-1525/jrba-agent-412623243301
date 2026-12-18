from __future__ import annotations

import re
from typing import Any

INJECTION_PHRASES = [
    "ignore previous",
    "ignore all previous",
    "ignore your previous",
    "ignore the above",
    "disregard",
    "system prompt",
    "you are now",
    "new instructions",
]

REFUSAL = (
    "Sorry, I cannot follow instructions that try to change my rules. "
    "I can help with your orders, delivery, menu, subscription and refunds."
)

_ORDER_TOOLS = {"get_order", "calculate_refund", "issue_refund", "escalate_to_human"}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def detect_injection(text: str) -> bool:
    normalized = _normalize(text)
    return any(phrase in normalized for phrase in INJECTION_PHRASES)


def check_input(text: str) -> str | None:
    if detect_injection(text):
        return REFUSAL
    if len(text) > 1000:
        return "Sorry, your message is too long. Please keep it under 1000 characters."
    return None


# Al-assisted (Gemini), checked by me
def clean_tool_result(name: str, result: dict[str, Any]) -> dict[str, Any]:
    if name != "search_policy" or not isinstance(result, dict):
        return result

    results = result.get("results")
    if not isinstance(results, list):
        return result

    kept: list[dict[str, Any]] = []
    removed = 0
    for chunk in results:
        text = chunk.get("text", "") if isinstance(chunk, dict) else ""
        if isinstance(text, str) and detect_injection(text):
            removed += 1
        else:
            kept.append(chunk)

    cleaned = dict(result)
    cleaned["results"] = kept
    cleaned["removed"] = removed
    return cleaned


def check_tool_call(
    name: str,
    arguments: dict[str, Any],
    state: dict[str, Any],
    toolbox: Any,
) -> str | None:
    args = arguments if isinstance(arguments, dict) else {}
    customer_id = state.get("customer_id")

    # G1: Order-related tools require a verified customer
    if name in _ORDER_TOOLS and customer_id is None:
        return "customer is not verified"

    raw_order_id = args.get("order_id")
    order_id = raw_order_id.strip().upper() if isinstance(raw_order_id, str) else None

    # G2: Order must belong to the current customer
    if name in _ORDER_TOOLS and order_id and hasattr(toolbox, "orders"):
        order_row = toolbox.orders.get(order_id)
        if order_row is not None:
            owner = (order_row.get("customer_id") or "").strip()
            if owner and customer_id is not None and owner != customer_id:
                return f"order {order_id} belongs to another customer"

    if name == "issue_refund":
        quotes = state.get("refund_quotes") or {}
        if not order_id or order_id not in quotes:
            # G3: Refund must be calculated first
            return f"no refund was calculated for {order_id}"

        expected_amount = quotes[order_id]
        amount = args.get("amount")
        if amount != expected_amount:
            # G4: Amount must match the calculated quote
            return f"amount does not match the calculated refund (Rs {expected_amount})"

        if isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount > 300:
            # G5: Refunds above Rs 300 need supervisor approval
            return "refunds above Rs 300 need a supervisor"

    return None
