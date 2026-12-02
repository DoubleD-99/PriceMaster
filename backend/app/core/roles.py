"""Роли пользователей и действующие для них разрешения."""

from enum import StrEnum


class Role(StrEnum):
    STOREKEEPER = "storekeeper"
    STORE_ADMIN = "store_admin"
    NETWORK_ADMIN = "network_admin"


class Permission(StrEnum):
    ANALYZE = "analyze"
    DECIDE_RECOMMENDATION = "decide_recommendation"
    VIEW_ANALYTICS = "view_analytics"
    MANAGE_SCOPE = "manage_scope"
    SELECT_STORE = "select_store"
    CHANGE_PASSWORD = "change_password"
    MANAGE_USERS = "manage_users"


_ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.STOREKEEPER: frozenset({Permission.CHANGE_PASSWORD}),
    Role.STORE_ADMIN: frozenset(
        {
            Permission.ANALYZE,
            Permission.DECIDE_RECOMMENDATION,
            Permission.VIEW_ANALYTICS,
            Permission.CHANGE_PASSWORD,
        }
    ),
    Role.NETWORK_ADMIN: frozenset(Permission),
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return _ROLE_PERMISSIONS[role]


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in permissions_for(role)
