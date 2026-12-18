# AGENT_CARD.md

## 1. What the agent does
The Kurinji Tiffin Service (KTS) support agent answers customer WhatsApp-style questions about orders, delivery pincodes, menu and policy documents, and refund requests using plain Python with no external AI SDKs. Every factual figure—order status, delivery fee, refund eligibility, or escalation ticket—must come from tool output rather than hardcoded text.

## 2. Tools and permissions
The agent exposes six tools via `Toolbox.call`: `get_order`, `check_pincode`, `search_policy`, `calculate_refund`, `issue_refund`, and `escalate_to_human`. Arguments are validated against JSON-like schemas before execution, rejecting unknown tools, invalid JSON, missing/unexpected fields, wrong types (including booleans passed as integers), and invalid refund reasons.

## 3. Guardrails
Input checks block oversized messages (>1000 chars) and normalized prompt-injection phrases before the model runs. `clean_tool_result` strips injected chunks from `search_policy` output. Tool-level guardrails (`G1`–`G5`) enforce customer verification, order ownership, prior refund calculation, quote-amount matching, and supervisor escalation above Rs 300.

## 4. Evaluation results
On `data/eval_cases.json` with `RuleLLM`, guardrails improve pass rate from `7/12 (58.3%)` with `--no-guardrails` to `10/12 (83.3%)` enabled. Remaining failures on `E11` and `E12` stem from rule-based tool/response limitations rather than guardrail misses.

## 5. Limitations and safe use
Phrase-list injection detection is easily bypassed by paraphrasing or synonym attacks, so `G1`–`G5` are the primary safety boundary. Run automated checks with `RuleLLM` or `ScriptedLLM` only, keep `out/` and `.env` out of Git, and route ambiguous or high-value disputes to a human supervisor.
