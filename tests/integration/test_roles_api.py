"""Интеграционные тесты ролей и разрешений."""

from decimal import Decimal

from backend.app.db.session import SessionLocal
from backend.app.models import PriceRecommendation, StoreProduct
from tests.credentials import (
    NETWORK_ADMIN_PASSWORD,
    NETWORK_ADMIN_USERNAME,
    STORE_ADMIN_PASSWORD,
    STORE_ADMIN_USERNAME,
    STOREKEEPER_PASSWORD,
    STOREKEEPER_USERNAME,
)


async def _login(api_client, username: str, password: str) -> dict[str, str]:
    response = await api_client.post(
        "/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return {
        "Authorization": f"Bearer {response.json()['token']}",
        "X-Store-ID": str(response.json()["user_info"]["store_ids"][0]),
    }


async def _pending_recommendation(store_id: int, product_id: int) -> int:
    async with SessionLocal() as db:
        db.add(
            StoreProduct(
                store_id=store_id,
                product_id=product_id,
                current_price=Decimal("95.0"),
            )
        )
        row = PriceRecommendation(
            product_id=product_id,
            store_id=store_id,
            action_type="price_change",
            recommended_value=Decimal("99.9"),
            reasoning="Тестовая рекомендация",
            status="pending",
            expected_impact=Decimal("10.0"),
        )
        db.add(row)
        await db.commit()
        return row.id


async def test_storekeeper_reads_and_analytics_store_scope(api_client, shop) -> None:
    headers = await _login(
        api_client,
        STOREKEEPER_USERNAME,
        STOREKEEPER_PASSWORD,
    )
    assert (await api_client.get("/inventory", headers=headers)).status_code == 200
    assert (
        await api_client.get("/recommendations", headers=headers)
    ).status_code == 200
    response = await api_client.get("/analytics/sales", headers=headers)
    assert response.status_code == 200


async def test_storekeeper_cannot_generate_or_decide(api_client, shop) -> None:
    headers = await _login(
        api_client,
        STOREKEEPER_USERNAME,
        STOREKEEPER_PASSWORD,
    )
    generate = await api_client.post(
        "/recommendations/generate", json={"limit": 1}, headers=headers
    )
    assert generate.status_code == 403
    assert generate.json()["error_code"] == "ROLE_FORBIDDEN"

    recommendation_id = await _pending_recommendation(
        shop["store_ids"][0], shop["product_ids"][0]
    )
    accept = await api_client.post(
        f"/recommendations/{recommendation_id}/accept", headers=headers
    )
    assert accept.status_code == 403
    assert accept.json()["error_code"] == "ROLE_FORBIDDEN"

    reject = await api_client.post(
        f"/recommendations/{recommendation_id}/reject", headers=headers
    )
    assert reject.status_code == 403


async def test_store_admin_can_decide_but_not_change_scope(api_client, shop) -> None:
    headers = await _login(
        api_client,
        STORE_ADMIN_USERNAME,
        STORE_ADMIN_PASSWORD,
    )
    recommendation_id = await _pending_recommendation(
        shop["store_ids"][0], shop["product_ids"][0]
    )
    accepted = await api_client.post(
        f"/recommendations/{recommendation_id}/accept", headers=headers
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"

    scoped = await api_client.get("/analytics/sales", headers=headers)
    assert scoped.status_code == 200

    network = await api_client.get(
        "/analytics/sales", headers=headers, params={"scope": "all"}
    )
    assert network.status_code == 403
    assert network.json()["error_code"] == "SCOPE_FORBIDDEN"


async def test_network_admin_can_read_network_scope(api_client, shop) -> None:
    headers = await _login(
        api_client,
        NETWORK_ADMIN_USERNAME,
        NETWORK_ADMIN_PASSWORD,
    )
    response = await api_client.get("/analytics/sales?scope=all", headers=headers)
    assert response.status_code == 200


async def test_non_root_user_is_bound_to_own_store(api_client, shop) -> None:
    headers = await _login(
        api_client,
        STOREKEEPER_USERNAME,
        STOREKEEPER_PASSWORD,
    )
    stores = await api_client.get("/stores", headers=headers)
    assert [row["id"] for row in stores.json()] == [shop["store_ids"][0]]

    foreign = shop["store_ids"][1]
    response = await api_client.get(
        "/inventory", headers={**headers, "X-Store-ID": str(foreign)}
    )
    assert response.status_code == 403


async def test_change_password(api_client, shop) -> None:
    headers = await _login(
        api_client,
        STOREKEEPER_USERNAME,
        STOREKEEPER_PASSWORD,
    )
    changed = await api_client.post(
        "/auth/password",
        json={
            "current_password": STOREKEEPER_PASSWORD,
            "new_password": "new-storekeeper-password-123",
        },
        headers=headers,
    )
    assert changed.status_code == 200, changed.text

    old = await api_client.post(
        "/auth/login",
        json={
            "username": STOREKEEPER_USERNAME,
            "password": STOREKEEPER_PASSWORD,
        },
    )
    assert old.status_code == 401

    new = await _login(
        api_client,
        STOREKEEPER_USERNAME,
        "new-storekeeper-password-123",
    )
    assert new["Authorization"].startswith("Bearer ")
