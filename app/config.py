"""Конфигурация приложения.

Загружается из переменных окружения и файла ``.env`` (python-dotenv под
капотом pydantic-settings). Здесь же параметры сети (HOST/PORT/PUBLIC_URL)
и фильтры коллектора дисков.

Значения по умолчанию рассчитаны на запуск «из коробки» без .env.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения, читаемые из окружения / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Сеть ---
    # 0.0.0.0 обязателен, чтобы приложение слушало все интерфейсы и было
    # доступно по http://10.100.30.222:8000.
    host: str = Field(default="0.0.0.0", description="Адрес прослушивания uvicorn")
    port: int = Field(default=8000, ge=1, le=65535, description="TCP-порт uvicorn")
    public_url: str = Field(
        default="http://10.100.30.222:8000",
        description="Публичный URL (для логов и README, во фронтенде не хардкодится)",
    )

    # --- Логирование ---
    log_level: str = Field(default="INFO", description="Уровень логирования")

    # --- Безопасность ---
    # Если задан — все /api/* требуют токен (Authorization: Bearer <token>
    # либо ?token=<token>). Пусто = авторизация выключена.
    auth_token: str = Field(default="", description="Bearer-токен для /api/* (пусто = выкл)")
    # Защитные HTTP-заголовки (CSP, nosniff, X-Frame-Options и т.д.).
    security_headers: bool = Field(default=True, description="Отдавать защитные HTTP-заголовки")

    # --- Диски ---
    disk_exclude_fstypes: str = Field(
        default="tmpfs,devtmpfs,overlay,squashfs,ramfs,autofs",
        description="Исключаемые файловые системы (через запятую)",
    )
    disk_exclude_mountpoints: str = Field(
        default="/boot/efi,/snap,/var/lib/docker",
        description="Исключаемые точки монтирования (через запятую)",
    )

    # --- Процессы ---
    top_processes: int = Field(default=5, ge=1, le=50, description="Размер топ-списка процессов")
    top_apps: int = Field(default=15, ge=1, le=200, description="Сколько приложений показывать в списке")

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        """Приводим уровень логирования к верхнему регистру."""
        return value.upper()

    @property
    def excluded_fstypes(self) -> set[str]:
        """Множество файловых систем, исключаемых из мониторинга дисков."""
        return {item.strip().lower() for item in self.disk_exclude_fstypes.split(",") if item.strip()}

    @property
    def excluded_mountpoints(self) -> set[str]:
        """Множество точек монтирования, исключаемых из мониторинга дисков."""
        return {item.strip() for item in self.disk_exclude_mountpoints.split(",") if item.strip()}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает кэшированный экземпляр настроек.

    Кэш можно сбросить через ``get_settings.cache_clear()`` (используется в тестах).
    """
    return Settings()
