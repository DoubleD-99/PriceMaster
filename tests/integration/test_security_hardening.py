import re

import pytest

from backend.app.api.v1.auth import REFRESH_COOKIE_NAME
from backend.app.core.config import settings
from backend.app.core.roles import Permission, Role, has_permission
from tests.credentials import (
    NETWORK_ADMIN_PASSWORD,
    NETWORK_ADMIN_USERNAME,
    STOREKEEPER_PASSWORD,
    STOREKEEPER_USERNAME,
)


async def _login(api_client, username: str, password: str) -> dict:
    response = await api_client.post(
        "/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_storekeeper_has_no_analytics_screen_permission() -> None:
    assert not has_permission(Role.STOREKEEPER, Permission.VIEW_ANALYTICS)
    assert has_permission(Role.STORE_ADMIN, Permission.VIEW_ANALYTICS)


async def test_refresh_rejects_foreign_origin(api_client, shop) -> None:
    await _login(api_client, NETWORK_ADMIN_USERNAME, NETWORK_ADMIN_PASSWORD)
    response = await api_client.post(
        "/auth/refresh", headers={"Origin": "http://evil.example"}
    )
    assert response.status_code == 403
    assert response.json()["error_code"] == "CSRF_FORBIDDEN"

    same_origin = await api_client.post(
        "/auth/refresh", headers={"Origin": "http://localhost:8080"}
    )
    assert same_origin.status_code == 200


async def test_password_change_revokes_existing_access_token(api_client, shop) -> None:
    result = await _login(api_client, STOREKEEPER_USERNAME, STOREKEEPER_PASSWORD)
    headers = {"Authorization": f"Bearer {result['token']}"}
    response = await api_client.post(
        "/auth/password",
        headers=headers,
        json={
            "current_password": STOREKEEPER_PASSWORD,
            "new_password": "new-storekeeper-password-123456",
        },
    )
    assert response.status_code == 200

    denied = await api_client.get("/stores", headers=headers)
    assert denied.status_code == 401
    assert denied.json()["error_code"] == "UNAUTHORIZED"


async def test_logout_revokes_refresh_and_access(api_client, shop) -> None:
    result = await _login(api_client, NETWORK_ADMIN_USERNAME, NETWORK_ADMIN_PASSWORD)
    refresh = api_client.cookies[REFRESH_COOKIE_NAME]
    access_headers = {"Authorization": f"Bearer {result['token']}"}

    logout = await api_client.post("/auth/logout")
    assert logout.status_code == 200

    api_client.cookies.set(REFRESH_COOKIE_NAME, refresh, path="/auth")
    refresh_again = await api_client.post("/auth/refresh")
    assert refresh_again.status_code == 401

    denied = await api_client.get("/stores", headers=access_headers)
    assert denied.status_code == 401


async def test_generate_rate_limit_returns_429(auth_client, shop, monkeypatch) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_GENERATE_PER_MINUTE", 1)
    headers = {"X-Store-ID": str(shop["store_ids"][0])}
    first = await auth_client.post(
        "/recommendations/generate", json={}, headers=headers
    )
    second = await auth_client.post(
        "/recommendations/generate", json={}, headers=headers
    )
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error_code"] == "RATE_LIMITED"
    assert second.headers["Retry-After"]


async def test_public_path_match_is_exact(api_client) -> None:
    response = await api_client.get("/auth/login-extra")
    assert response.status_code == 401


async def test_request_id_is_validated(api_client) -> None:
    response = await api_client.get(
        "/health", headers={"X-Request-ID": "x" * 200 + "<script>"}
    )
    assert response.status_code == 200
    assert len(response.headers["X-Request-ID"]) <= 128
    assert re.fullmatch(r"[A-Za-z0-9._-]{1,128}", response.headers["X-Request-ID"])


async def test_analytics_rejects_sql_injection_payload(auth_client, shop) -> None:
    response = await auth_client.get(
        "/analytics/sales",
        headers={"X-Store-ID": str(shop["store_ids"][0])},
        params={"category": "' OR 1=1 --"},
    )
    assert response.status_code == 200
    assert "error_code" not in response.json()


def test_safe_error_message_masks_provider_keys() -> None:
    from backend.app.core.logging import safe_error_message

    masked = safe_error_message("gsk_abc123DEF sk-or-v1-deadbeef Bearer abc.def")
    assert "gsk_abc123DEF" not in masked
    assert "sk-or-v1-deadbeef" not in masked
    assert "abc.def" not in masked


def test_samesite_none_is_rejected() -> None:
    with pytest.raises(ValueError):
        settings.__class__(AUTH_COOKIE_SAMESITE="none")
