from sqlalchemy import select

from backend.app.core.passwords import verify_password
from backend.app.core.roles import Role
from backend.app.db.session import SessionLocal
from backend.app.models import User
from backend.create_user import create_user


async def test_create_user_writes_password_hash_to_db(shop) -> None:
    await create_user("cli_user", Role.NETWORK_ADMIN, None, "cli-password-123")

    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.username == "cli_user"))

    assert user is not None
    assert user.role == Role.NETWORK_ADMIN.value
    assert user.store_id is None
    assert user.password_hash != "cli-password-123"
    assert verify_password("cli-password-123", user.password_hash)


async def test_create_user_rejects_duplicate(shop) -> None:
    await create_user("cli_user", Role.NETWORK_ADMIN, None, "cli-password-123")

    try:
        await create_user("CLI_USER", Role.NETWORK_ADMIN, None, "other-password")
    except ValueError as exc:
        assert "уже существует" in str(exc)
    else:
        raise AssertionError("duplicate user should be rejected")
