"""Unit-тесты цикла агента (SDD §3.2.1, §6.1, §8; §7.1 - LLM замокан).

- parse_recommendation: валидный JSON, ```json-блок, битый JSON,
  выход за рамки схемы (action_type, лимит действий);
- analyze_product: цикл LLM -> tool -> LLM -> финальный JSON с мок-клиентом;
  tool_calls_used перезаписывается реальным списком (аудит);
- retry при битом первом ответе (repair в messages);
- принудительный финальный JSON без tools на последней итерации;
- RuntimeError при ненастроенном LLM.
"""

import asyncio
import json
import logging
import re
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from backend.app.db.session import SessionLocal
from backend.app.schemas.ai import AIAction, AIRecommendationResponse
from backend.app.services.ai import agent, prompts


def test_system_prompt_is_compact_and_batches_tools() -> None:
    assert len(prompts.SYSTEM_PROMPT) < 1400
    assert "Одним блоком" in prompts.SYSTEM_PROMPT
    assert "calculate_write_off_impact" in prompts.SYSTEM_PROMPT
    assert "suggest_price" in prompts.SYSTEM_PROMPT
    assert "best_price" in prompts.SYSTEM_PROMPT
    assert '"actions"' in prompts.SYSTEM_PROMPT


def test_llm_call_logs_structured_event(caplog) -> None:
    response = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    )
    with caplog.at_level(logging.INFO):
        agent._log_llm_call("tools_0", time.perf_counter(), response=response)

    record = caplog.records[-1]
    assert record.event == "llm_call"
    assert record.stage == "tools_0"
    assert record.total_tokens == 15


VALID_JSON = json.dumps(
    {"actions": [{"action_type": "price_change", "recommended_value": 99.99}]},
    ensure_ascii=False,
)
REORDER_JSON = json.dumps(
    {"actions": [{"action_type": "reorder", "recommended_value": 12.0}]},
    ensure_ascii=False,
)


def _llm_response(content=None, tool_calls=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls)
            )
        ]
    )


def _tool_call(name: str, arguments: str, call_id: str = "call_1"):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _client(side_effect: list) -> SimpleNamespace:
    return SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=AsyncMock(side_effect=side_effect))
        )
    )


def test_parse_valid_json() -> None:
    parsed = agent.parse_recommendation(VALID_JSON)
    assert len(parsed.actions) == 1
    assert parsed.actions[0].action_type == "price_change"


def test_parse_json_in_code_fence() -> None:
    parsed = agent.parse_recommendation(f"```json\n{VALID_JSON}\n```")
    assert parsed.actions[0].recommended_value == 100.0


def test_parse_broken_json_raises() -> None:
    with pytest.raises(json.JSONDecodeError):
        agent.parse_recommendation("не json вовсе")


def test_parse_too_many_actions() -> None:
    data = {
        "actions": [
            {"action_type": "price_change", "recommended_value": 90.0} for _ in range(4)
        ]
    }
    with pytest.raises(Exception) as exc_info:
        agent.parse_recommendation(json.dumps(data))
    assert "actions" in str(exc_info.value)


def test_parse_bad_action_type() -> None:
    data = {"actions": [{"action_type": "giveaway", "recommended_value": 1.0}]}
    with pytest.raises(Exception) as exc_info:
        agent.parse_recommendation(json.dumps(data))
    assert "action_type" in str(exc_info.value)


def test_parse_numeric_fields_from_tool_objects() -> None:
    data = json.loads(VALID_JSON)
    data["actions"][0]["recommended_value"] = {
        "new_price": 120.56,
        "current_price": 130.0,
    }
    parsed = agent.parse_recommendation(json.dumps(data))
    assert parsed.actions[0].recommended_value == 120.6


def test_parse_single_action_compat() -> None:
    parsed = agent.parse_recommendation(
        json.dumps({"action_type": "price_change", "recommended_value": 90.0})
    )
    assert parsed.actions[0].action_type == "price_change"


def test_parse_json_surrounded_by_text() -> None:
    parsed = agent.parse_recommendation(
        f"Вот ответ агента:\n{VALID_JSON}\nНадеюсь, помогло."
    )
    assert parsed.actions[0].action_type == "price_change"


def test_parse_recommendation_rejects_non_finite_values() -> None:
    with pytest.raises(ValidationError):
        agent.parse_recommendation(
            '{"actions":[{"action_type":"price_change","recommended_value":"NaN"}]}'
        )
    with pytest.raises(ValidationError):
        agent.parse_recommendation(
            '{"actions":[{"action_type":"price_change","recommended_value":1e999}]}'
        )


def test_remaining_timeout_caps_and_expires(monkeypatch) -> None:
    monkeypatch.setattr(agent.settings, "LLM_TIMEOUT_SECONDS", 60.0)
    assert agent._remaining_timeout(time.monotonic() + 10) == pytest.approx(
        10, abs=0.01
    )
    with pytest.raises(RuntimeError, match="deadline"):
        agent._remaining_timeout(time.monotonic() - 1)


def test_request_extras_disable_groq_reasoning(monkeypatch) -> None:
    monkeypatch.setattr(agent.settings, "LLM_API_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(agent.settings, "LLM_MODEL", "openai/gpt-oss-20b")
    extras = agent._request_extras()
    assert extras["extra_body"]["reasoning_effort"] == "low"
    assert extras["extra_body"]["include_reasoning"] is False


async def test_finalize_actions_builds_complementary_actions(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    facts = {
        "get_stock_level": {"total_quantity": 35, "min_days_to_expiry": 1},
        "get_sales_trend": {"trend": "rising", "avg_daily_sales": 2.0},
        "calculate_reorder_amount": {
            "reorder_amount": 6,
            "current_stock": 35,
            "min_stock": 10,
            "avg_daily_sales": 2.0,
            "expected_impact": 900.0,
        },
        "calculate_write_off_impact": {
            "expired_quantity": 4,
            "expected_impact": -200.0,
        },
        "suggest_price": [{"best_price": 420.0, "best_impact": -1111.5}],
        "calculate_margin_impact": [
            {
                "new_price": 420.0,
                "current_price": 451.7,
                "at_risk_quantity": 30,
                "expected_impact": -1111.5,
            },
            {
                "new_price": 100.0,
                "current_price": 451.7,
                "at_risk_quantity": 30,
                "expected_impact": -12309.5,
            },
        ],
    }
    actions = [
        AIAction(action_type="write_off", recommended_value=4.0),
        AIAction(action_type="price_change", recommended_value=100.0),
        AIAction(action_type="reorder", recommended_value=6.0),
    ]
    async with SessionLocal() as session:
        result = await agent._finalize_actions(
            actions, product_id, store_id, session, facts
        )

    assert [action.action_type for action in result] == [
        "write_off",
        "price_change",
        "reorder",
    ]
    price = result[1]
    assert price.recommended_value == 420.0
    assert "расчёт по спросу и риску истечения" in price.reasoning
    assert "Снижаем" in price.reasoning
    assert "повышаем" not in price.reasoning.lower()
    assert price.expected_impact == -1111.5
    assert "-1111.5" not in price.reasoning


async def test_finalize_price_reasoning_omits_impact_sentence() -> None:
    facts = {
        "get_stock_level": {"total_quantity": 35, "min_days_to_expiry": 1},
        "suggest_price": {"best_price": 542.0},
        "calculate_margin_impact": {
            "new_price": 542.0,
            "current_price": 451.7,
            "at_risk_quantity": 30,
            "expected_impact": 3160.5,
        },
    }
    result = await agent._finalize_actions(
        [AIAction(action_type="price_change", recommended_value=100.0)],
        1,
        1,
        None,
        facts,
    )
    reasoning = result[0].reasoning
    assert "Эффект за" not in reasoning
    assert "3160.5" not in reasoning
    assert "Цена выбрана по максимальной марже" not in reasoning
    assert result[0].expected_impact == 3160.5


async def test_finalize_reorder_reasoning_explains_formula() -> None:
    facts = {
        "get_sales_trend": {"days": 30},
        "calculate_reorder_amount": {
            "reorder_amount": 180,
            "current_stock": 25,
            "min_stock": 10,
            "avg_daily_sales": 6.2,
            "avg_daily_window_days": 30,
            "shelf_life_days": 365,
            "replenishment_days": 30,
            "lead_time_days": 3,
            "horizon_demand": 186.0,
            "target_stock": 196,
            "pack_size": 12,
            "packs": 15,
            "current_price": 111.1,
            "base_cost": 75.0,
            "expected_impact": 6498.0,
        },
    }
    result = await agent._finalize_actions(
        [AIAction(action_type="reorder", recommended_value=180.0)],
        2,
        1,
        None,
        facts,
    )
    reasoning = result[0].reasoning
    assert "Спрос 6.2 шт/день за 30 дн" in reasoning
    assert "Горизонт закупки 30 дн (срок годности 365 дн)" in reasoning
    assert "Поставка 3 дн" in reasoning
    assert "За 30 дн уйдёт ~186.0 шт" in reasoning
    assert "Нужно 196 шт" in reasoning
    assert "Докупаем 180 шт (15 упаковок по 12 шт)" in reasoning
    assert "144.4" not in reasoning
    assert "×" not in reasoning


async def test_analyze_product_tool_loop(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    tool_call = _tool_call(
        "calculate_reorder_amount",
        json.dumps({"product_id": product_id, "store_id": store_id}),
    )
    client = _client(
        [
            _llm_response(tool_calls=[tool_call]),
            _llm_response(content=REORDER_JSON),
        ]
    )
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert isinstance(result, AIRecommendationResponse)
    assert [action.action_type for action in result.actions] == ["reorder"]
    assert result.tool_calls_used == ["calculate_reorder_amount"]
    assert client.chat.completions.create.await_count == 2
    sent_messages = client.chat.completions.create.await_args_list[0].kwargs["messages"]
    user_text = sent_messages[1]["content"]
    assert f"store_id={store_id}" in user_text
    assert f"product_id={product_id}" in user_text or f"id={product_id}" in user_text
    assert "Сегодня:" in user_text
    assert re.search(r"\d{4}-\d{2}-\d{2}", user_text)


async def test_execute_tool_calls_runs_in_parallel(monkeypatch) -> None:
    started: list[float] = []

    async def fake_call_tool(name, args, db):
        started.append(time.monotonic())
        await asyncio.sleep(0.05)
        return {"name": name}

    monkeypatch.setattr(agent.tools, "call_tool", fake_call_tool)
    calls = [_tool_call("get_stock_level", "{}", f"call_{idx}") for idx in range(3)]
    begin = time.perf_counter()
    results = await agent._execute_tool_calls(calls, product_id=1, store_id=1, facts={})
    elapsed = time.perf_counter() - begin

    assert len(results) == 3
    assert elapsed < 0.12


async def test_execute_tool_calls_normalizes_context(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    call = _tool_call(
        "check_external_factors",
        json.dumps({"date": "2026-11-29", "store_id": 999}),
        "call_1",
    )
    results = await agent._execute_tool_calls(
        [call], product_id=product_id, store_id=store_id
    )
    assert results[0]["result"]["store_id"] == store_id


async def test_analyze_product_forces_final_answer(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    args = json.dumps({"product_id": product_id, "store_id": store_id})
    client = _client(
        [
            _llm_response(
                tool_calls=[_tool_call("calculate_reorder_amount", args, f"call_{idx}")]
            )
            for idx in range(agent.MAX_TOOL_ITERATIONS - 1)
        ]
        + [_llm_response(content=REORDER_JSON)]
    )
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert [action.action_type for action in result.actions] == ["reorder"]
    assert client.chat.completions.create.await_count == agent.MAX_TOOL_ITERATIONS
    last_call = client.chat.completions.create.await_args_list[-1].kwargs
    assert "tools" not in last_call
    assert any(
        "Tools больше не вызывай" in str(m.get("content", ""))
        for m in last_call["messages"]
    )


async def test_analyze_product_ignores_tool_calls_on_final_attempt(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    args = json.dumps({"product_id": product_id, "store_id": store_id})
    responses = [
        _llm_response(
            tool_calls=[_tool_call("calculate_reorder_amount", args, f"call_{idx}")]
        )
        for idx in range(agent.MAX_TOOL_ITERATIONS - 1)
    ]
    responses.append(
        _llm_response(
            content=REORDER_JSON,
            tool_calls=[_tool_call("calculate_reorder_amount", args, "ignored")],
        )
    )
    client = _client(responses)
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert [action.action_type for action in result.actions] == ["reorder"]
    assert len(result.tool_calls_used) == agent.MAX_TOOL_ITERATIONS - 1
    assert "tools" not in client.chat.completions.create.await_args_list[-1].kwargs


async def test_analyze_product_malformed_response_raises_runtime_error(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    client = _client([SimpleNamespace(choices=[])])
    async with SessionLocal() as session:
        with pytest.raises(RuntimeError, match="choices"):
            await agent.analyze_product(product_id, store_id, session, client=client)


async def test_analyze_product_empty_answer_nudges_model(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    client = _client([_llm_response(content=""), _llm_response(content=REORDER_JSON)])
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert result.actions == []
    messages = client.chat.completions.create.await_args_list[1].kwargs["messages"]
    assert any("Ответ пустой" in str(m.get("content", "")) for m in messages)


async def test_analyze_product_repair_retry(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    client = _client(
        [
            _llm_response(content="``` не тот JSON"),
            _llm_response(content=REORDER_JSON),
        ]
    )
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert result.actions == []
    repair_call = client.chat.completions.create.await_args_list[1].kwargs
    sent_messages = repair_call["messages"]
    assert any(
        "не прошёл валидацию" in str(m.get("content", "")) for m in sent_messages
    )
    assert "tools" not in repair_call


async def test_analyze_product_broken_tool_args(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    tool_call = _tool_call("get_stock_level", "не json")
    client = _client(
        [
            _llm_response(tool_calls=[tool_call]),
            _llm_response(content=REORDER_JSON),
        ]
    )
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert result.tool_calls_used == ["get_stock_level"]


async def test_analyze_product_tool_not_allowed(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    tool_call = _tool_call("delete_all_tables", "{}")
    client = _client(
        [
            _llm_response(tool_calls=[tool_call]),
            _llm_response(content=REORDER_JSON),
        ]
    )
    async with SessionLocal() as session:
        result = await agent.analyze_product(
            product_id, store_id, session, client=client
        )
    assert result.tool_calls_used == ["delete_all_tables"]


async def test_analyze_product_requires_llm_config(monkeypatch) -> None:
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "LLM_API_URL", "")
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    with pytest.raises(RuntimeError, match="не настроен"):
        await agent.analyze_product(1, 1, db=None)
