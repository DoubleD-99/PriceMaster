import argparse
import json
import sys
from datetime import datetime
from typing import Any

EVENTS = {
    "llm_call",
    "tool_call",
    "llm_analysis",
    "recommendation_error",
    "recommendation_batch",
}
LABELS = {
    "llm_call": "LLM",
    "tool_call": "TOOL",
    "llm_analysis": "DONE",
    "recommendation_error": "ERR",
    "recommendation_batch": "BATCH",
}


def short(value: Any, limit: int = 120) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= limit else f"{text[: limit - 3]}..."


def clock(value: Any) -> str:
    if not isinstance(value, str):
        return "?"
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone()
        return parsed.strftime("%H:%M:%S.%f")[:-3]
    except ValueError:
        return value[11:23] if len(value) >= 23 else value


def duration(value: Any) -> str:
    if value is None:
        return "-"
    try:
        ms = float(value)
    except (TypeError, ValueError):
        return "-"
    return f"{ms / 1000:.2f}s" if ms >= 1000 else f"{ms:.0f}ms"


def detail(record: dict[str, Any]) -> str:
    event = record["event"]
    parts: list[str] = []

    if event == "llm_call":
        if record.get("total_tokens") is not None:
            parts.append(f"tok={record['total_tokens']}")
        if record.get("tool_calls") is not None:
            parts.append(f"tools={record['tool_calls']}")
    elif event == "tool_call":
        if record.get("result") is not None:
            parts.append(f"res={short(record['result'])}")
        elif record.get("tool_args") is not None and record.get("status") != "ok":
            parts.append(f"args={short(record['tool_args'], 80)}")
    elif event == "llm_analysis":
        if record.get("iterations") is not None:
            parts.append(f"iter={record['iterations']}")
        if record.get("tool_calls") is not None:
            parts.append(f"tools={record['tool_calls']}")
        if record.get("action_type") is not None:
            parts.append(f"action={record['action_type']}")
    elif event == "recommendation_batch":
        parts.append(f"created={record.get('created_count', 0)}")
        parts.append(f"errors={record.get('errors', 0)}")

    if record.get("product_id") is not None:
        parts.append(f"product={record['product_id']}")
    if record.get("store_id") is not None:
        parts.append(f"store={record['store_id']}")
    if record.get("error_code"):
        parts.append(f"err={record['error_code']}")
    if record.get("error"):
        parts.append(f"msg={short(record['error'], 80)}")
    return " ".join(parts)


def format_line(record: dict[str, Any]) -> str:
    event = record["event"]
    name = (
        record.get("stage") if event == "llm_call" else record.get("tool", event)
    ) or event
    status = record.get("status") or (
        "error" if event == "recommendation_error" else "-"
    )
    request_id = (record.get("request_id") or "-")[:8]
    return (
        f"{clock(record.get('timestamp')):<12} "
        f"{request_id:<8} "
        f"{LABELS[event]:<5} "
        f"{short(name, 24):<24} "
        f"{short(status, 8):<8} "
        f"{duration(record.get('duration_ms')):>9}  "
        f"{detail(record)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if not args.raw:
        print(
            f"{'TIME':<12} {'REQ':<8} {'KIND':<5} {'NAME':<24} {'STATUS':<8} "
            f"{'DUR':>9}  DETAIL",
            flush=True,
        )
    shown = 0
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        try:
            record = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if record.get("event") not in EVENTS:
            continue
        print(stripped if args.raw else format_line(record), flush=True)
        shown += 1
        if args.limit and shown >= args.limit:
            break


if __name__ == "__main__":
    main()
