"""Интеграционные тесты управления пользователями."""

from sqlalchemy import func, select

from backend.app.core.passwords import verify_password
from backend.app.core.roles import Role
from backend.app.db.session import SessionLocal
from backend.app.models import User
from tests.credentials import (
    NETWORK_ADMIN_PASSWORD,
    NETWORK_ADMIN_USERNAME,
    STOREKEEPER_PASSWORD,
    STOREKEEPER_USERNAME,
)


async def _login(api_client, username: str, password: str) -> dict[str, str]:
    response = await api_client.post(
        "/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def test_network_admin_can_create_list_update_and_delete_user(auth_client, shop):
    store_id = shop["store_ids"][0]
    created = await auth_client.post(
        "/users",
        json={
            "username": "new_keeper",
            "password": "new-password-123",
            "role": "storekeeper",
            "store_id": store_id,
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    listed = await auth_client.get("/users")
    assert listed.status_code == 200
    assert any(row["username"] == "new_keeper" for row in listed.json())

    updated = await auth_client.patch(
        f"/users/{user_id}",
        json={"role": "store_admin", "store_id": store_id, "is_active": False},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["role"] == "store_admin"
    assert body["is_active"] is False

    async with SessionLocal() as db:
        password_hash = await db.scalar(
            select(User.password_hash).where(User.id == user_id)
        )
    assert verify_password("new-password-123", password_hash)

    deleted = await auth_client.delete(f"/users/{user_id}")
    assert deleted.status_code == 204


async def test_user_management_requires_network_admin(api_client, shop):
    headers = await _login(api_client, STOREKEEPER_USERNAME, STOREKEEPER_PASSWORD)
    response = await api_client.get("/users", headers=headers)
    assert response.status_code == 403
    assert response.json()["error_code"] == "ROLE_FORBIDDEN"


async def test_blocking_user_revokes_old_access_token(api_client, shop):
    keeper_headers = await _login(
        api_client, STOREKEEPER_USERNAME, STOREKEEPER_PASSWORD
    )
    admin_headers = await _login(
        api_client, NETWORK_ADMIN_USERNAME, NETWORK_ADMIN_PASSWORD
    )

    async with SessionLocal() as db:
        keeper_id = await db.scalar(
            select(User.id).where(func.lower(User.username) == STOREKEEPER_USERNAME)
        )

    blocked = await api_client.patch(
        f"/users/{keeper_id}", json={"is_active": False}, headers=admin_headers
    )
    assert blocked.status_code == 200

    old_token = await api_client.get("/stores", headers=keeper_headers)
    assert old_token.status_code == 401


async def test_cannot_remove_last_active_network_admin(auth_client, shop):
    async with SessionLocal() as db:
        admin_id = await db.scalar(
            select(User.id).where(
                func.lower(User.username) == NETWORK_ADMIN_USERNAME,
                User.role == Role.NETWORK_ADMIN.value,
            )
        )

    response = await auth_client.patch(f"/users/{admin_id}", json={"is_active": False})
    assert response.status_code == 409
