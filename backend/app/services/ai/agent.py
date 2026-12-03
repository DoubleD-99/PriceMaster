"""Оркестратор AI-агента: цикл Tool Calling (SDD §3.2.1).

Поток (вызывается из POST /recommendations/generate):
1. system (prompts.py) + user с контекстом -> chat.completions с tools=
   (whitelist из tools.REGISTRY, §3.2.2);
2. LLM возвращает tool_calls -> выполняем их через tools.call_tool
   (read-only доступ, timeout 10 c) -> результаты возвращаем модели;
3. повторяем до финального текстового ответа (не более MAX_TOOL_ITERATIONS);
4. парсим финальный JSON и валидируем AIRecommendationResponse (§6.1);
   при ValidationError / битом JSON - короткий repair (до 2 повторов, §8);
5. tool_calls_used перезаписывается реальным списком вызванных tools
   (поле для аудита - не доверяем модели). В историю LLM попадает только
   проекция полей tool-результата, полные данные остаются в facts.

Автоматическое применение цены не допускается: tools только читают, применение -
исключительно POST /recommendations/{id}/accept (§3.2.5).

Клиент LLM параметризуем (параметр client) - unit-тесты гоняют цикл с
моком, без реального API (§7.1).
"""

import asyncio
import json
import logging
import math
import time
from datetime import UTC, datetime
from typing import Any

from openai import AsyncOpenAI
from pydantic import ValidationError

from backend.app.core.config import settings
from backend.app.core.logging import safe_error_message
from backend.app.db.session import SessionLocal
from backend.app.schemas.ai import AIAction, AIRecommendationResponse
from backend.app.services.ai import prompts, tools
from backend.app.services.calculations import round_money

# Лимит последовательных вызовов tools в одном цикле (защита от зацикливания).
# Некоторые провайдеры вызывают инструменты по одному за ответ, поэтому 3 мало.
MAX_TOOL_ITERATIONS = 8
# Попытки починить невалидный JSON от LLM (см. «Итоговый JSON», §8).
MAX_REPAIR_ATTEMPTS = 2
_TOOL_SEMAPHORE = asyncio.Semaphore(5)

logger = logging.getLogger(__name__)

_RECOMMENDED_VALUE_KEYS = (
    "recommended_value",
    "new_price",
    "reorder_amount",
    "total_quantity",
    "quantity",
    "units",
)

_TOOL_CONTEXT_KEYS: dict[str, tuple[str, ...]] = {
    "get_stock_level": ("total_quantity", "min_days_to_expiry"),
    "get_sales_trend": ("days", "avg_daily_sales", "trend", "change_pct"),
    "check_external_factors": ("available", "demand_multiplier"),
    "calculate_reorder_amount": (
        "reorder_amount",
        "current_stock",
        "min_stock",
        "avg_daily_sales",
        "pack_size",
        "packs",
        "expected_impact",
    ),
    "suggest_price": ("best_price", "current_price", "best_impact"),
    "calculate_margin_impact": ("new_price", "current_price", "expected_impact"),
    "calculate_write_off_impact": ("expired_quantity", "expected_impact"),
}


def _tool_context(name: str, result: dict) -> dict:
    """В LLM-историю — только поля, влияющие на решение; facts остаются полными."""
    keys = _TOOL_CONTEXT_KEYS.get(name)
    if keys is None:
        return result
    return {key: result[key] for key in keys if key in result}


def _finite_number(value: float) -> float | None:
    return value if math.isfinite(value) else None


def _to_number(value: Any, keys: tuple[str, ...]) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _finite_number(float(value))
    if isinstance(value, str):
        try:
            return _finite_number(float(value.replace(",", ".").strip()))
        except ValueError:
            return None
    if isinstance(value, dict):
        for key in keys:
            if key in value:
                number = _to_number(value[key], keys)
                if number is not None:
                    return number
    return None


def _round_number(value: float) -> float:
    """Округлить числовое поле ответа LLM до одного знака."""
    return float(round_money(value))


def _remaining_timeout(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise RuntimeError("LLM analysis deadline exceeded")
    return min(settings.LLM_TIMEOUT_SECONDS, remaining)


def _message_from_response(response: Any) -> Any:
    try:
        return response.choices[0].message
    except (AttributeError, IndexError, TypeError) as exc:
        raise RuntimeError("LLM вернула ответ без choices/message") from exc


def _fact(facts: dict[str, Any], name: str, **match: Any) -> dict:
    value = facts.get(name, [])
    items = value if isinstance(value, list) else [value]
    for item in reversed(items):
        if not isinstance(item, dict):
            continue
        if all(item.get(key) == expected for key, expected in match.items()):
            return item
    return items[-1] if items and isinstance(items[-1], dict) else {}


def make_client() -> AsyncOpenAI | None:
    """Создать клиент внешнего OpenAI-совместимого API; None - если не настроен."""
    if not settings.LLM_API_URL or not settings.LLM_API_KEY:
        return None
    return AsyncOpenAI(
        base_url=settings.LLM_API_URL or None,
        api_key=settings.LLM_API_KEY,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=settings.LLM_MAX_RETRIES,
    )


def _request_extras() -> dict:
    """Не тратить Reasoning-токены GPT-OSS на Groq без нужды."""
    url = settings.LLM_API_URL.lower()
    model = settings.LLM_MODEL.lower()
    if "groq" in url and model.startswith("openai/gpt-oss"):
        return {
            "extra_body": {
                "reasoning_effort": "low",
                "include_reasoning": False,
            }
        }
    return {}


def _error_code(error: BaseException) -> str:
    status = getattr(error, "status_code", None)
    return str(status) if status is not None else type(error).__name__


def _log_llm_call(
    stage: str,
    started: float,
    *,
    response: Any = None,
    error: BaseException | None = None,
    **extra: Any,
) -> None:
    payload: dict[str, Any] = {
        "event": "llm_call",
        "stage": stage,
        "model": settings.LLM_MODEL,
        "status": "error" if error is not None else "ok",
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    usage = getattr(response, "usage", None)
    if usage is not None:
        payload.update(
            prompt_tokens=getattr(usage, "prompt_tokens", 0),
            completion_tokens=getattr(usage, "completion_tokens", 0),
            total_tokens=getattr(usage, "total_tokens", 0),
        )
    if error is not None:
        payload.update(error_code=_error_code(error), error=safe_error_message(error))
    payload.update(extra)
    logger.info("llm call", extra=payload)


def parse_recommendation(text: str) -> AIRecommendationResponse:
    """JSON из ответа LLM (часто в ```json-блоке) -> Pydantic (§6.1).

    Числа, пришедшие объектами tools, приводятся к числу и округляются до одного
    знака; одиночный action_type для совместимости превращается в actions.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.removeprefix("```json").removeprefix("```")
        cleaned = cleaned.removesuffix("```").strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    data: Any = json.loads(cleaned)
    if isinstance(data, dict) and "actions" not in data and "action_type" in data:
        data = {"actions": [data]}
    if isinstance(data, dict):
        data = dict(data)
        actions = data.get("actions", [])
        for action in actions:
            if isinstance(action, dict) and "recommended_value" in action:
                number = _to_number(
                    action["recommended_value"], _RECOMMENDED_VALUE_KEYS
                )
                if number is not None:
                    action["recommended_value"] = _round_number(number)
    return AIRecommendationResponse.model_validate(data)


async def _execute_tool_calls(
    tool_calls: list[Any],
    *,
    product_id: int,
    store_id: int,
    facts: dict[str, Any] | None = None,
) -> list[dict]:
    """Выполнить независимые tool_calls параллельно, в отдельных сессиях."""
    suggestion = _fact(facts or {}, "suggest_price")

    async def run_one(call: Any) -> dict:
        name = call.function.name
        try:
            args = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            args = None
        if not isinstance(args, dict):
            result = {
                "error_code": "TOOL_BAD_ARGUMENTS",
                "message": "Аргументы инструмента не являются валидным JSON-объектом",
            }
        else:
            try:
                args = tools.prepare_tool_args(
                    name,
                    args,
                    product_id=product_id,
                    store_id=store_id,
                    suggested_price=suggestion.get("best_price"),
                )
            except (TypeError, ValueError) as exc:
                result = {
                    "error_code": "TOOL_BAD_ARGUMENTS",
                    "message": safe_error_message(exc),
                }
            else:
                async with _TOOL_SEMAPHORE, SessionLocal() as session:
                    result = await tools.call_tool(name, args, session)
        return {"tool_call_id": call.id, "name": name, "result": result}

    return list(await asyncio.gather(*(run_one(call) for call in tool_calls)))


async def _parse_with_repair(
    client: AsyncOpenAI,
    content: str,
    deadline: float,
) -> AIRecommendationResponse:
    """Retry-цикл парсинга: битый ответ -> отдельный запрос без истории tools."""
    text = content
    last_error: Exception | None = None
    for attempt in range(MAX_REPAIR_ATTEMPTS):
        try:
            return parse_recommendation(text)
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = exc
            if isinstance(exc, ValidationError) and exc.errors():
                detail = exc.errors()[0]
                error_text = f"{detail.get('loc', '')}: {detail.get('msg', '')}"
            else:
                error_text = str(exc)
            repair_messages = [
                {"role": "system", "content": prompts.REPAIR_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"{prompts.build_repair_prompt(error_text[:300])}\n"
                        f"Невалидный ответ: {text[:400]}"
                    ),
                },
            ]
            stage = f"repair_{attempt}"
            started = time.perf_counter()
            try:
                response = await client.chat.completions.create(
                    model=settings.LLM_MODEL,
                    messages=repair_messages,
                    timeout=_remaining_timeout(deadline),
                    **_request_extras(),
                )
            except Exception as llm_error:
                _log_llm_call(stage, started, error=llm_error)
                raise
            _log_llm_call(stage, started, response=response)
            text = _message_from_response(response).content or ""
    raise last_error  # type: ignore[misc]


async def _finalize_actions(
    actions: list[AIAction],
    product_id: int,
    store_id: int,
    db: Any,
    facts: dict[str, Any],
    used_tools: list[str] | None = None,
) -> list[AIAction]:
    finalized: list[AIAction] = []
    seen: set[str] = set()
    stock = _fact(facts, "get_stock_level")
    sales = _fact(facts, "get_sales_trend")
    reorder = _fact(facts, "calculate_reorder_amount")
    write_off = _fact(facts, "calculate_write_off_impact")
    suggestion = _fact(facts, "suggest_price")
    if (
        not suggestion
        and db is not None
        and any(action.action_type == "price_change" for action in actions)
    ):
        async with SessionLocal() as session:
            suggestion = await tools.call_tool(
                "suggest_price",
                {"product_id": product_id, "store_id": store_id},
                session,
            )
        if used_tools is not None:
            used_tools.append("suggest_price")
    if "error_code" in suggestion:
        suggestion = {}
    for action in actions:
        if action.action_type in seen:
            continue
        seen.add(action.action_type)

        if action.action_type == "price_change":
            if "best_price" not in suggestion:
                continue
            new_price = float(round_money(suggestion["best_price"]))
            impact = _fact(facts, "calculate_margin_impact", new_price=new_price)
            if not impact or float(impact.get("new_price", 0)) != new_price:
                if db is None:
                    continue
                async with SessionLocal() as session:
                    impact = await tools.call_tool(
                        "calculate_margin_impact",
                        {
                            "product_id": product_id,
                            "store_id": store_id,
                            "new_price": new_price,
                        },
                        session,
                    )
                if used_tools is not None:
                    used_tools.append("calculate_margin_impact")
            if "error_code" in impact:
                continue
            current = float(impact["current_price"])
            if new_price <= 0 or new_price == current:
                continue
            parts: list[str] = []
            if stock.get("total_quantity") is not None:
                parts.append(f"Остаток {stock['total_quantity']} шт")
            risk = int(impact.get("at_risk_quantity") or 0)
            days = stock.get("min_days_to_expiry")
            if risk and days is not None:
                parts.append(f"{risk} шт истекает через {days} дн")
            elif sales.get("trend") == "rising":
                parts.append("Продажи растут")
            elif sales.get("trend") == "falling":
                parts.append("Продажи падают")
            direction = "Снижаем" if new_price < current else "Повышаем"
            parts.append(f"{direction} цену с {current:.1f} ₽ до {new_price:.1f} ₽")
            parts.append("Эту цену выбрал расчёт по спросу и риску истечения")
            value = float(impact["expected_impact"])
            finalized.append(
                AIAction(
                    action_type="price_change",
                    recommended_value=new_price,
                    reasoning=". ".join(parts) + ".",
                    expected_impact=value,
                )
            )

        elif action.action_type == "reorder":
            amount = int(reorder.get("reorder_amount") or 0)
            if amount <= 0:
                continue
            window = sales.get("days") or reorder.get("avg_daily_window_days")
            lead_days = reorder.get("lead_time_days") or 0
            horizon = reorder.get("replenishment_days")
            shelf_life = reorder.get("shelf_life_days")
            horizon_demand = reorder.get("horizon_demand")
            target_stock = reorder.get("target_stock")
            pack_size = int(reorder.get("pack_size") or 1)
            packs = reorder.get("packs")
            parts = []
            if reorder.get("current_stock") is not None:
                parts.append(f"Остаток {reorder['current_stock']} шт")
            if reorder.get("min_stock") is not None:
                parts.append(f"Минимум {reorder['min_stock']} шт")
            if reorder.get("avg_daily_sales") is not None:
                suffix = f" за {window} дн" if window else ""
                demand = round(float(reorder["avg_daily_sales"]))
                parts.append(f"Спрос {demand} шт/день{suffix}")
            if horizon:
                suffix = f" (срок годности {shelf_life} дн)" if shelf_life else ""
                parts.append(f"Горизонт закупки {horizon} дн{suffix}")
            if lead_days:
                parts.append(f"Поставка {lead_days} дн")
            if horizon_demand is not None and horizon:
                demand_total = round(float(horizon_demand))
                parts.append(f"За {horizon} дн уйдёт ~{demand_total} шт")
            if target_stock is not None:
                parts.append(f"Нужно {target_stock} шт")
            purchase = f"Докупаем {amount} шт"
            if pack_size > 1 and packs:
                purchase += f" ({packs} упаковок по {pack_size} шт)"
            parts.append(purchase)
            value = float(reorder.get("expected_impact", 0))
            finalized.append(
                AIAction(
                    action_type="reorder",
                    recommended_value=float(amount),
                    reasoning=". ".join(parts) + ".",
                    expected_impact=value,
                )
            )

        elif action.action_type == "write_off":
            quantity = int(write_off.get("expired_quantity") or 0)
            if quantity <= 0:
                continue
            value = float(write_off.get("expected_impact", 0))
            finalized.append(
                AIAction(
                    action_type="write_off",
                    recommended_value=float(quantity),
                    reasoning=(
                        f"Просрочено {quantity} шт. Списываем {quantity} шт. "
                        f"Убыток по себестоимости: {value:.1f} ₽."
                    ),
                    expected_impact=value,
                )
            )
    for action in finalized:
        if len(action.reasoning) > 500:
            action.reasoning = action.reasoning[:497].rstrip() + "..."
    return finalized


async def analyze_product(
    product_id: int,
    store_id: int,
    db: Any,
    client: AsyncOpenAI | None = None,
) -> AIRecommendationResponse:
    """Полный цикл анализа товара: tool calls -> финальный JSON (§3.2.1)."""
    client = client or make_client()
    if client is None:
        raise RuntimeError(
            "LLM API не настроен: задайте LLM_API_URL / LLM_API_KEY в .env"
        )

    today = datetime.now(UTC).date().isoformat()

    messages: list[dict] = [
        {"role": "system", "content": prompts.SYSTEM_PROMPT},
        {
            "role": "user",
            "content": prompts.build_analysis_prompt(product_id, store_id, today),
        },
    ]
    used_tools: list[str] = []
    facts: dict[str, Any] = {}
    content = ""
    analysis_started = time.perf_counter()
    deadline = analysis_started + settings.LLM_TOTAL_TIMEOUT_SECONDS
    for iteration in range(MAX_TOOL_ITERATIONS):
        final_attempt = iteration == MAX_TOOL_ITERATIONS - 1
        if final_attempt:
            messages.append({"role": "user", "content": prompts.build_final_prompt()})
        stage = f"tools_{iteration}"
        started = time.perf_counter()
        request_kwargs: dict[str, Any] = {
            "model": settings.LLM_MODEL,
            "messages": messages,
            "timeout": _remaining_timeout(deadline),
            **_request_extras(),
        }
        if not final_attempt:
            request_kwargs["tools"] = tools.openai_tools_schema()
        try:
            response = await client.chat.completions.create(**request_kwargs)
        except Exception as llm_error:
            _log_llm_call(
                stage,
                started,
                error=llm_error,
                product_id=product_id,
                store_id=store_id,
            )
            raise
        message = _message_from_response(response)
        tool_calls = [] if final_attempt else (message.tool_calls or [])
        _log_llm_call(
            stage,
            started,
            response=response,
            product_id=product_id,
            store_id=store_id,
            iteration=iteration,
            tool_calls=len(tool_calls),
            ignored_tool_calls=len(message.tool_calls or []) if final_attempt else 0,
            final=final_attempt or not tool_calls,
        )
        content = message.content or ""
        if not tool_calls:
            if content.strip() or final_attempt:
                break
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Ответ пустой. Продолжи сбор данных через tools или верни "
                        "финальный JSON."
                    ),
                }
            )
            continue
        messages.append(
            {
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in tool_calls
                ],
            }
        )
        for item in await _execute_tool_calls(
            tool_calls, product_id=product_id, store_id=store_id, facts=facts
        ):
            used_tools.append(item["name"])
            if isinstance(item["result"], dict) and "error_code" not in item["result"]:
                facts.setdefault(item["name"], []).append(item["result"])
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": item["tool_call_id"],
                    "content": json.dumps(
                        _tool_context(item["name"], item["result"]),
                        ensure_ascii=False,
                        default=str,
                    ),
                }
            )
    else:
        logger.error(
            "llm analysis failed",
            extra={
                "event": "llm_analysis",
                "status": "error",
                "reason": "max_iterations",
                "product_id": product_id,
                "store_id": store_id,
                "iterations": MAX_TOOL_ITERATIONS,
                "duration_ms": round(
                    (time.perf_counter() - analysis_started) * 1000, 1
                ),
            },
        )
        raise RuntimeError(
            f"Агент не дошёл до финального ответа за {MAX_TOOL_ITERATIONS} "
            "итераций tool calls"
        )

    recommendation = await _parse_with_repair(client, content, deadline)
    recommendation.actions = await _finalize_actions(
        recommendation.actions, product_id, store_id, db, facts, used_tools
    )
    recommendation.tool_calls_used = used_tools
    logger.info(
        "llm analysis",
        extra={
            "event": "llm_analysis",
            "status": "ok",
            "product_id": product_id,
            "store_id": store_id,
            "iterations": iteration + 1,
            "tool_calls": len(used_tools),
            "action_types": [action.action_type for action in recommendation.actions],
            "duration_ms": round((time.perf_counter() - analysis_started) * 1000, 1),
        },
    )
    return recommendation
