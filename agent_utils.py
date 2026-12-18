from __future__ import annotations

import json
import math
import re


def parse_tool_call(text):
    """Read a tool call that a model wrote as text, for example:
    Action: {"name": "get_order", "arguments": {"order_id": "KTS1004"}}
    (it may be inside ```json fences).
    Return (name, arguments), or None if the text has no JSON object.
    """
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape = False
    end = -1
    for i in range(start, len(text)):
        ch = text[i]
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if not in_string:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break

    if end == -1:
        return None

    data = json.loads(text[start : end + 1])
    return data["name"], data.get("arguments", {})


# Al-assisted (Gemini), checked by me
def trim_history(messages, max_messages):
    """Keep the system message (always messages[0]) plus the newest
    messages, max_messages in total.
    """
    if max_messages <= 0 or not messages:
        return []
    if len(messages) <= max_messages:
        return list(messages)
    if max_messages == 1:
        return [messages[0]]
    tail_count = max_messages - 1
    return [messages[0]] + list(messages[-tail_count:])


def should_stop(step, max_steps, response):
    """True when the agent must stop: the response has no tool calls
    (key missing or list empty), or step has reached max_steps.
    """
    calls = response.get("tool_calls") or []
    if not calls:
        return True
    return step >= max_steps


def is_repeated_call(previous, current):
    """True if current calls the same tool with the same arguments
    as previous. previous may be None.
    """
    if previous is None:
        return False
    prev_args = json.dumps(previous.get("arguments", {}), sort_keys=True)
    curr_args = json.dumps(current.get("arguments", {}), sort_keys=True)
    return previous.get("name") == current.get("name") and prev_args == curr_args


def estimate_tokens(text):
    """Rough token count used for cost limits:
    number of characters / 4, rounded UP. Empty text is 0.
    """
    if not text:
        return 0
    return math.ceil(len(text) / 4)


def redact_phone(text):
    """Hide 10-digit Indian mobile numbers (first digit 6-9) except the
    last 4 digits: 9876543210 -> XXXXXX3210.
    """
    return re.sub(r"\b[6-9]\d{9}\b", lambda m: "XXXXXX" + m.group(0)[-4:], text)
