import base64

from backend.app.core.passwords import hash_password, verify_password


def _transport(password: str) -> str:
    encoded = base64.b64encode(password.encode("utf-8")).decode("ascii")
    return f"b64:{encoded}"


def test_transport_password_is_decoded_before_hashing() -> None:
    password = "пароль-123"
    password_hash = hash_password(_transport(password))
    assert verify_password(_transport(password), password_hash)
    assert verify_password(password, password_hash)


def test_plain_password_still_works() -> None:
    password_hash = hash_password("plain-password")
    assert verify_password("plain-password", password_hash)


def test_broken_transport_prefix_is_treated_as_plain() -> None:
    password_hash = hash_password("b64:not-base64")
    assert verify_password("b64:not-base64", password_hash)
