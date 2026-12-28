"""Application settings loaded from environment variables (.env supported)."""
from __future__ import annotations

import logging
import secrets
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("cpf.config")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8",
                                      case_sensitive=False, extra="ignore")

    app_name: str = "CloudPhoneFarm"
    environment: str = "development"
    secret_key: str = ""
    database_url: str = "sqlite:///./data/cpf.db"
    access_token_expire_minutes: int = 480
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # Bootstrap admin (created only when the users table is empty).
    initial_admin_email: str | None = None
    initial_admin_password: str | None = None

    # Local runtime: only enable where the Android SDK / docker are available.
    local_runtime_enabled: bool = True

    poll_interval_seconds: float = 5.0
    metrics_interval_seconds: float = 15.0
    metrics_retention_hours: int = 24
    host_health_interval_seconds: float = 30.0
    max_parallel_tasks: int = 8
    agent_timeout_seconds: float = 30.0
    appium_url: str = "http://127.0.0.1:4723"

    adb_shell_allowlist: str = (
        "getprop,dumpsys,pm list,pm path,settings get,wm,am start,am force-stop,input,ls"
    )
    adb_path: str = "adb"
    emulator_path: str = "emulator"
    avdmanager_path: str = "avdmanager"
    docker_path: str = "docker"
    log_dir: str = "/tmp/cpf-logs"

    screen_stream_interval_seconds: float = 0.8
    boot_timeout_seconds: int = 180
    stop_timeout_seconds: int = 45

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def shell_allowlist(self) -> list[str]:
        return [p.strip() for p in self.adb_shell_allowlist.split(",") if p.strip()]

    def ensure_secret_key(self) -> None:
        if not self.secret_key:
            if self.environment == "production":
                raise RuntimeError(
                    "SECRET_KEY is not set. Generate one with 'openssl rand -hex 48' and "
                    "put it in your environment/.env before starting in production."
                )
            self.secret_key = secrets.token_urlsafe(48)
            logger.warning("SECRET_KEY not set: using an ephemeral key (tokens reset on restart).")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_secret_key()
    return settings
