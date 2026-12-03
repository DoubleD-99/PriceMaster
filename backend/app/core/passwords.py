"""Хеширование и проверка паролей пользователей."""

import base64
import binascii

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()
DUMMY_HASH = _hasher.hash("not-a-real-password")
TRANSPORT_PREFIX = "b64:"


def _decode_transport_password(password: str) -> str:
    if not password.startswith(TRANSPORT_PREFIX):
        return password
    encoded = password[len(TRANSPORT_PREFIX) :]
    try:
        return base64.b64decode(encoded, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return password


def hash_password(password: str) -> str:
    return _hasher.hash(_decode_transport_password(password))


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, _decode_transport_password(password))
    except (InvalidHashError, VerifyMismatchError, VerificationError):
        return False
