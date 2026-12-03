"""Контракт HTTP API для параллельной разработки (SDD §6.4–6.7)."""

from decimal import Decimal
from typing import get_args

from backend.app.main import app
from backend.app.schemas import (
    ErrorResponse,
    InventoryAlertsOut,
    LoginRequest,
    PasswordChangeRequest,
    ProductOut,
    RecommendationGenerateRequest,
    RecommendationOut,
    SalesAnalyticsOut,
    UserInfo,
)


def test_auth_contract_fields() -> None:
    assert set(LoginRequest.model_fields) == {"username", "password"}
    assert set(PasswordChangeRequest.model_fields) == {
        "current_password",
        "new_password",
    }
    assert set(UserInfo.model_fields) == {
        "user_id",
        "username",
        "role",
        "store_id",
        "store_ids",
    }


def test_iteration2_paths_are_exposed() -> None:
    paths = app.openapi()["paths"]
    assert "/users" in paths
    assert "/users/{user_id}" in paths
    assert "/inventory/alerts" in paths
    assert "/recommendations/generate" in paths
    assert "/recommendations" in paths
    assert "/recommendations/{recommendation_id}/accept" in paths
    assert "/recommendations/{recommendation_id}/reject" in paths
    assert "/products/{product_id}/price" in paths
    assert "/products/{product_id}/price-history" in paths


def test_money_fields_serialize_with_one_digit() -> None:
    product = ProductOut(
        id=1,
        name="Товар",
        category="Категория",
        base_cost=Decimal("12.34"),
        shelf_life_days=7,
        min_stock=1,
        pack_size=6,
    )
    assert product.model_dump()["base_cost"] == Decimal("12.3")


def test_recommendation_contract_fields() -> None:
    assert set(RecommendationOut.model_fields) == {
        "id",
        "product_id",
        "store_id",
        "action_type",
        "recommended_value",
        "current_price",
        "current_stock",
        "reasoning",
        "status",
        "expected_impact",
        "created_at",
        "tool_calls_used",
    }
    assert RecommendationGenerateRequest().limit == 10
    assert RecommendationGenerateRequest().product_id is None


def test_alert_and_error_contract_fields() -> None:
    assert set(InventoryAlertsOut.model_fields) == {"expiring_soon", "low_stock"}
    assert set(ErrorResponse.model_fields) == {"error_code", "message", "details"}


def test_sales_analytics_contract_fields() -> None:
    assert set(SalesAnalyticsOut.model_fields) == {
        "summary",
        "by_day",
        "by_product",
        "by_category",
    }
    assert (
        "total_profit"
        in SalesAnalyticsOut.model_fields["summary"].annotation.model_fields
    )
    day_model = get_args(SalesAnalyticsOut.model_fields["by_day"].annotation)[0]
    product_model = get_args(SalesAnalyticsOut.model_fields["by_product"].annotation)[0]
    assert "profit" in day_model.model_fields
    assert "category" in product_model.model_fields


def test_openapi_matches_runtime_header_and_error_contract() -> None:
    schema = app.openapi()
    error_ref = {"$ref": "#/components/schemas/ErrorResponse"}
    store_scoped = {
        "/inventory": "get",
        "/wms/receiving": "post",
        "/recommendations": "get",
        "/analytics/sales": "get",
    }
    for path, method in store_scoped.items():
        operation = schema["paths"][path][method]
        headers = [
            parameter
            for parameter in operation["parameters"]
            if parameter["name"] == "X-Store-ID"
        ]
        assert len(headers) == 1
        assert headers[0]["required"] is True
        assert (
            operation["responses"]["400"]["content"]["application/json"]["schema"]
            == error_ref
        )
    protected = schema["paths"]["/stores"]["get"]["responses"]
    assert protected["400"]["content"]["application/json"]["schema"] == error_ref
    assert protected["403"]["content"]["application/json"]["schema"] == error_ref
    validation = schema["paths"]["/auth/login"]["post"]["responses"]["422"]
    assert validation["content"]["application/json"]["schema"] == error_ref
    assert "HTTPValidationError" not in schema["components"]["schemas"]
