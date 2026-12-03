import json
import logging

from backend.app.core.logging import (
    JsonFormatter,
    reset_request_id,
    safe_error_message,
    set_request_id,
)
from backend.app.services.ai import tools


def test_json_formatter_includes_request_id_and_extra() -> None:
    token = set_request_id("req-1")
    try:
        record = logging.LogRecord(
            name="backend.app.services.ai.tools",
            level=logging.INFO,
            pathname="",
            lineno=1,
            msg="tool call",
            args=(),
            exc_info=None,
        )
        record.__dict__.update(
            event="tool_call", tool="get_stock_level", duration_ms=1.2
        )
        payload = json.loads(JsonFormatter().format(record))
    finally:
        reset_request_id(token)

    assert payload["request_id"] == "req-1"
    assert payload["event"] == "tool_call"
    assert payload["tool"] == "get_stock_level"
    assert payload["duration_ms"] == 1.2


def test_safe_error_message_redacts_secrets() -> None:
    message = safe_error_message("API key sk-abc12345 и Authorization: Bearer tok-xyz")
    assert "sk-abc12345" not in message
    assert "tok-xyz" not in message
    assert "<redacted>" in message


def test_tool_call_logs_structured_event(caplog) -> None:
    with caplog.at_level(logging.INFO):
        tools._log_tool_call(
            "get_stock_level",
            {"product_id": 1, "store_id": 2},
            0.0,
            status="ok",
            result={"total_quantity": 6},
        )

    record = caplog.records[-1]
    assert record.event == "tool_call"
    assert record.tool == "get_stock_level"
    assert record.status == "ok"
    assert record.tool_args == {"product_id": 1, "store_id": 2}
