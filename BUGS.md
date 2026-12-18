# BUGS.md

| # | Function | What goes wrong | Cause in the code | Fix | How I found it |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `parse_tool_call` | Crashes with `JSONDecodeError` on nested `arguments` JSON | Used `find("{")` and first `find("}")` instead of brace matching | Added balanced-brace extraction respecting strings and escapes | Failing test with nested `arguments` dict |
| 2 | `trim_history` | Drops the system message when trimming history | Returned `messages[-max_messages:]` without `messages[0]` | Kept `messages[0]` plus the newest `max_messages - 1` messages | Failing test checking `msgs[0]` remained `"S"` |
| 3 | `should_stop` | Raises `KeyError` when `tool_calls` is omitted; misses `step == max_steps` | Indexed `response["tool_calls"]` and used `step > max_steps` | Used `.get("tool_calls") or []` and `step >= max_steps` | Starter test and missing-key `should_stop` check |
| 4 | `is_repeated_call` | Flags different calls to the same tool as repeats | Compared only `previous["name"] == current["name"]` | Compared both tool name and canonicalized arguments | Failing test with `KTS1004` vs `KTS1013` |
| 5 | `estimate_tokens` | Under-counts tokens on non-multiples of 4 | Used `len(text) // 4` instead of ceiling rounding | Used `math.ceil(len(text) / 4)` with `0` guard for empty text | Check-yourself test for `"abcde"` and `"Where is my order KTS1013?"` |
| 6 | `redact_phone` | Verified against Indian 10-digit mobile format | Needed regression test coverage for `6-9` prefix & last-4 masking | Kept `\b[6-9]\d{9}\b` -> `XXXXXX` + last 4 digits and added tests | Check-yourself test on `9876543210` and `044-2345678` |
