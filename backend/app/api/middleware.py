"""Middleware: request id, rate limit and tenant/auth checks (SDD §3.4)."""

import logging
import re
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from backend.app.api.errors import error_response
from backend.app.core.config import settings
from backend.app.core.logging import reset_request_id, set_request_id
from backend.app.core.rate_limit import client_ip, request_limiter
from backend.app.core.security import AuthError, TokenPayload, decode_access_token

logger = logging.getLogger(__name__)

PUBLIC_PATHS = frozenset(
    {
        "/auth/login",
        "/auth/refresh",
        "/auth/logout",
        "/docs",
        "/docs/",
        "/redoc",
        "/openapi.json",
        "/health",
    }
)
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        supplied_id = request.headers.get("X-Request-ID", "")
        request_id = (
            supplied_id if _REQUEST_ID_RE.fullmatch(supplied_id) else str(uuid.uuid4())
        )
        request.state.request_id = request_id
        token = set_request_id(request_id)
        try:
            response = await call_next(request)
        finally:
            reset_request_id(token)
        response.headers["X-Request-ID"] = request_id
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Ограничивает частоту запросов по IP и группе маршрута."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if not settings.RATE_LIMIT_ENABLED or request.url.path in {"/health"}:
            return await call_next(request)
        path = request.url.path
        if path == "/auth/refresh":
            group = "refresh"
            limit = settings.RATE_LIMIT_REFRESH_PER_MINUTE
        elif path == "/recommendations/generate":
            group = "generate"
            limit = settings.RATE_LIMIT_GENERATE_PER_MINUTE
        elif path == "/auth/login":
            return await call_next(request)
        else:
            group = "general"
            limit = settings.RATE_LIMIT_GENERAL_PER_MINUTE
        retry_after = request_limiter.check(
            f"{client_ip(request)}:{group}", max_events=limit
        )
        if retry_after is not None:
            return error_response(
                status_code=429,
                error_code="RATE_LIMITED",
                message="Слишком много запросов. Попробуйте позже.",
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)


class TenantMiddleware(BaseHTTPMiddleware):
    """Проверяет токен на приватных маршрутах и согласует X-Store-ID."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        if path in PUBLIC_PATHS:
            return await call_next(request)

        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            return error_response(
                status_code=401,
                error_code="UNAUTHORIZED",
                message="Требуется Authorization: Bearer <token>",
            )

        try:
            payload: TokenPayload = decode_access_token(
                authorization.removeprefix("Bearer ")
            )
        except AuthError as exc:
            logger.info(
                "auth failed",
                extra={"request_id": getattr(request.state, "request_id", None)},
            )
            return error_response(
                status_code=401,
                error_code="UNAUTHORIZED",
                message=str(exc),
            )

        store_header = request.headers.get("X-Store-ID")
        if store_header is not None:
            try:
                store_id = int(store_header)
            except ValueError:
                return error_response(
                    status_code=400,
                    error_code="INVALID_STORE_ID",
                    message="X-Store-ID должен быть целым числом",
                )
            if store_id not in payload.store_ids:
                return error_response(
                    status_code=403,
                    error_code="STORE_FORBIDDEN",
                    message="Магазин не входит в список доступных для токена",
                )

        request.state.user = payload
        return await call_next(request)
