"""Pydantic-схема AI-агента.

AIRecommendationResponse - контракт финального ответа агента (SDD §6.1):
агент возвращает набор действий на один товар; reasoning и expected_impact
заполняются системой из результатов tools, а не моделью.
"""

from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

RecommendationActionType = Literal["price_change", "reorder", "write_off"]


class AIAction(BaseModel):
    action_type: RecommendationActionType
    recommended_value: FiniteFloat
    reasoning: str = ""
    expected_impact: FiniteFloat = 0.0


class AIRecommendationResponse(BaseModel):
    actions: list[AIAction] = Field(default_factory=list, max_length=3)
    tool_calls_used: list[str] = Field(default_factory=list)
