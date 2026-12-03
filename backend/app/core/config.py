"""Application configuration from environment variables."""

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_VALUES = {"FORTUNA812", "secret", "supersecret"}
_PLACEHOLDER_MARKERS = ("измените", "change_me", "changeme", "replace", "your-")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+asyncpg://user:pass@db:5432/pricemaster"
    LLM_API_URL: str = ""
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""
    LLM_TIMEOUT_SECONDS: float = 60.0
    LLM_TOTAL_TIMEOUT_SECONDS: float = 180.0
    LLM_MAX_RETRIES: int = 3
    JWT_SECRET_KEY: str = ""
    ACCESS_TOKEN_TTL_MINUTES: int = 15
    REFRESH_TOKEN_TTL_DAYS: int = 30
    AUTH_COOKIE_SECURE: bool = False
    AUTH_COOKIE_SAMESITE: str = "lax"
    ALLOWED_ORIGINS: str = "http://localhost:8080,http://127.0.0.1:8080"
    APP_ENV: str = "dev"
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_WINDOW_SECONDS: int = 300
    LOGIN_LOCKOUT_SECONDS: int = 900
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_GENERAL_PER_MINUTE: int = 120
    RATE_LIMIT_REFRESH_PER_MINUTE: int = 30
    RATE_LIMIT_GENERATE_PER_MINUTE: int = 2
    TRUST_PROXY_HEADERS: bool = False
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        return tuple(
            origin.strip().rstrip("/")
            for origin in self.ALLOWED_ORIGINS.split(",")
            if origin.strip()
        )

    @field_validator("JWT_SECRET_KEY", mode="before")
    @classmethod
    def _strip(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _validate_secrets(self) -> "Settings":
        value = self.JWT_SECRET_KEY
        lowered = value.lower()
        if not value:
            raise ValueError("JWT_SECRET_KEY must be set")
        if value in _INSECURE_VALUES or any(m in lowered for m in _PLACEHOLDER_MARKERS):
            raise ValueError(
                "JWT_SECRET_KEY must be a non-default, non-placeholder value"
            )
        if len(value) < 16:
            raise ValueError("JWT_SECRET_KEY must be at least 16 characters")
        return self

    @model_validator(mode="after")
    def _validate_auth(self) -> "Settings":
        if self.ACCESS_TOKEN_TTL_MINUTES <= 0 or self.REFRESH_TOKEN_TTL_DAYS <= 0:
            raise ValueError("Auth TTL settings must be positive")
        samesite = self.AUTH_COOKIE_SAMESITE.lower()
        if samesite not in {"lax", "strict"}:
            raise ValueError("AUTH_COOKIE_SAMESITE must be lax or strict")
        return self

    @model_validator(mode="after")
    def _validate_runtime(self) -> "Settings":
        if self.APP_ENV.lower() not in {"dev", "test", "staging", "prod"}:
            raise ValueError("APP_ENV must be dev, test, staging or prod")
        values = (
            self.RATE_LIMIT_GENERAL_PER_MINUTE,
            self.RATE_LIMIT_REFRESH_PER_MINUTE,
            self.RATE_LIMIT_GENERATE_PER_MINUTE,
        )
        if any(value <= 0 for value in values):
            raise ValueError("Rate limit settings must be positive")
        return self

    @model_validator(mode="after")
    def _validate_llm(self) -> "Settings":
        if self.LLM_API_URL and not self.LLM_MODEL.strip():
            raise ValueError("LLM_MODEL must be set when LLM_API_URL is set")
        if self.LLM_TIMEOUT_SECONDS <= 0 or self.LLM_TOTAL_TIMEOUT_SECONDS <= 0:
            raise ValueError("LLM timeout settings must be positive")
        return self


settings = Settings()
