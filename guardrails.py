from __future__ import annotations

from typing import Any


def check_input(text: str) -> str | None:
    return None


def check_tool_call(name: str, arguments: dict[str, Any], state: dict[str, Any], toolbox: Any) -> str | None:
    return None


def clean_tool_result(name: str, result: dict[str, Any]) -> dict[str, Any]:
    return result
