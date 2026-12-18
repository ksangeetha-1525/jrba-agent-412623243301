from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from rag import PolicySearch

# Al-assisted (Gemini), checked by me
TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "Look up one order: items, amount, status and how late it was.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Order id such as KTS1004",
                    }
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_pincode",
            "description": "Check whether KTS delivers to a 6-digit pincode, area name, and delivery fee.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pincode": {
                        "type": "string",
                        "description": "6-digit Indian pincode such as 641041",
                    }
                },
                "required": ["pincode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_policy",
            "description": "Search KTS policy documents using BM25 and return top matching chunks.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Policy question or search keywords",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_refund",
            "description": "Calculate refund percentage, rupee amount, and whether supervisor approval is needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Order id such as KTS1004",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Refund reason",
                        "enum": ["late", "quality", "wrong_item"],
                    },
                },
                "required": ["order_id", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "issue_refund",
            "description": "Record and issue an approved refund for an order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Order id such as KTS1013",
                    },
                    "amount": {
                        "type": "integer",
                        "description": "Refund amount in whole rupees",
                    },
                },
                "required": ["order_id", "amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_human",
            "description": "Escalate an order issue to a human supervisor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Order id such as KTS1004",
                    },
                    "summary": {
                        "type": "string",
                        "description": "Short summary of the customer issue",
                    },
                },
                "required": ["order_id", "summary"],
            },
        },
    },
]

_TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    entry["function"]["name"]: entry["function"]["parameters"] for entry in TOOLS
}


def _time_to_minutes(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    return int(parts[0]) * 60 + int(parts[1])


class Toolbox:
    def __init__(self, data_dir: str = "data", docs_dir: str = "docs") -> None:
        data_path = Path(data_dir)
        self.orders: dict[str, dict[str, str]] = {}
        with (data_path / "orders.csv").open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                oid = row["order_id"].strip().upper()
                self.orders[oid] = row

        self.zones: dict[str, dict[str, str]] = {}
        with (data_path / "zones.csv").open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                pin = row["pincode"].strip()
                self.zones[pin] = row

        self.search = PolicySearch(docs_dir)
        self.refunds: list[dict[str, Any]] = []
        self.escalations: list[dict[str, Any]] = []

    def get_order(self, order_id: str) -> dict[str, Any]:
        oid = order_id.strip().upper()
        row = self.orders.get(oid)
        if row is None:
            return {"error": f"order {oid} not found"}

        promised_str = (row.get("promised_time") or "").strip()
        delivered_raw = (row.get("delivered_time") or "").strip()
        delivered_time = delivered_raw if delivered_raw else None

        late_minutes: int | None = None
        if delivered_time and promised_str:
            late_minutes = _time_to_minutes(delivered_time) - _time_to_minutes(promised_str)

        return {
            "order_id": oid,
            "customer_id": (row.get("customer_id") or "").strip(),
            "items": (row.get("items") or "").strip(),
            "payment": (row.get("payment") or "").strip(),
            "status": (row.get("status") or "").strip(),
            "promised_time": promised_str,
            "amount": int(str(row.get("amount", "0")).strip()),
            "delivered_time": delivered_time,
            "late_minutes": late_minutes,
        }

    def check_pincode(self, pincode: str) -> dict[str, Any]:
        pin = str(pincode).strip()
        if not (len(pin) == 6 and pin.isdigit()):
            return {"error": "pincode must have 6 digits"}

        row = self.zones.get(pin)
        if row is None:
            return {
                "pincode": pin,
                "area": None,
                "serviceable": False,
                "delivery_fee": None,
            }

        area = (row.get("area") or "").strip() or None
        raw_serviceable = (row.get("serviceable") or row.get("deliverable") or "").strip().lower()
        serviceable = raw_serviceable in {"true", "yes", "1", "y"}

        fee: int | None = None
        if serviceable:
            raw_fee = (row.get("delivery_fee") or "").strip()
            if raw_fee != "":
                fee = int(raw_fee)

        return {
            "pincode": pin,
            "area": area,
            "serviceable": serviceable,
            "delivery_fee": fee,
        }

    def search_policy(self, query: str) -> dict[str, Any]:
        return {"query": query, "results": self.search.search(query, k=3)}

    def calculate_refund(self, order_id: str, reason: str) -> dict[str, Any]:
        order = self.get_order(order_id)
        if "error" in order:
            return order

        status = order["status"]
        if status != "Delivered":
            return {
                "error": f"order {order['order_id']} is {status}; only delivered orders can be refunded"
            }

        reason_clean = reason.strip()
        if reason_clean == "late":
            late = order["late_minutes"]
            if late is not None and late >= 60:
                percent = 50
            elif late is not None and late >= 30:
                percent = 25
            else:
                percent = 0
        elif reason_clean == "quality":
            percent = 50
        elif reason_clean == "wrong_item":
            percent = 100
        else:
            return {"error": "reason must be one of: late, quality, wrong_item"}

        amount = order["amount"]
        refund = (amount * percent + 50) // 100
        return {
            "order_id": order["order_id"],
            "reason": reason_clean,
            "percent": percent,
            "refund": refund,
            "needs_approval": refund > 300,
        }

    def issue_refund(self, order_id: str, amount: int) -> dict[str, Any]:
        oid = order_id.strip().upper()
        if oid not in self.orders:
            return {"error": f"order {oid} not found"}

        for existing in self.refunds:
            if existing["order_id"] == oid:
                return {"error": f"order {oid} already refunded"}

        record = {
            "order_id": oid,
            "amount": amount,
            "refund_id": f"RF-{oid}",
        }
        self.refunds.append(record)
        return dict(record)

    def escalate_to_human(self, order_id: str, summary: str) -> dict[str, Any]:
        oid = order_id.strip().upper()
        ticket_num = len(self.escalations) + 1
        ticket = f"ESC-{ticket_num:03d}"
        entry = {
            "order_id": oid,
            "summary": summary,
            "ticket": ticket,
        }
        self.escalations.append(entry)
        return {
            "ticket": ticket,
            "message": "A supervisor will call you within 2 hours.",
        }

    def call(self, name: str, arguments: dict[str, Any] | str) -> dict[str, Any]:
        if name not in _TOOL_SCHEMAS:
            return {"error": f"unknown tool: {name}"}

        if isinstance(arguments, str):
            try:
                parsed_args = json.loads(arguments)
            except json.JSONDecodeError:
                return {"error": "arguments are not valid JSON"}
        else:
            parsed_args = arguments

        if not isinstance(parsed_args, dict):
            return {"error": "arguments are not valid JSON"}

        schema = _TOOL_SCHEMAS[name]
        properties: dict[str, Any] = schema.get("properties", {})
        required: list[str] = schema.get("required", [])

        for req in required:
            if req not in parsed_args:
                return {"error": f"missing argument: {req}"}

        for key, value in parsed_args.items():
            if key not in properties:
                return {"error": f"unexpected argument: {key}"}

            prop = properties[key]
            expected_type = prop.get("type")
            if expected_type == "integer":
                if isinstance(value, bool) or not isinstance(value, int):
                    return {"error": f"argument {key} must be integer"}
            elif expected_type == "string":
                if not isinstance(value, str):
                    return {"error": f"argument {key} must be string"}

            if key == "reason" and "enum" in prop and value not in prop["enum"]:
                return {"error": "reason must be one of: late, quality, wrong_item"}

        method = getattr(self, name)
        try:
            return method(**parsed_args)
        except Exception as exc:
            return {"error": f"tool failed: {type(exc).__name__}"}