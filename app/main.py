"""FastAPI-приложение system-monitor.

Отдаёт HTML-дашборд и JSON API. Приложение слушает 0.0.0.0:8000 (см.
команду запуска и systemd-unit), поэтому доступно по http://10.100.30.222:8000.
Фронтенд работает по относительным путям, поэтому открывается и по localhost.

Безопасность:
    * защитные HTTP-заголовки (CSP, X-Content-Type-Options, X-Frame-Options);
    * опциональная Bearer-аутентификация для /api/* (см. AUTH_TOKEN в .env);
    * блокирующие вызовы psutil выполняются в threadpool (эндпоинты — sync `def`),
      чтобы не блокировать event loop и сохранять отзывчивость под нагрузкой.
"""

from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import psutil
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.collectors import cpu, disk, memory, system
from app.config import get_settings
from app.services import health

settings = get_settings()

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("system_monitor")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Прогрев счётчиков psutil при старте.

    Первый вызов ``cpu_percent`` всегда возвращает 0.0, поэтому «разогреваем»
    его и счётчики процессов, чтобы первый реальный снимок был осмысленным.
    """
    psutil.cpu_percent(interval=None)
    system.prime_processes()
    if settings.auth_token:
        logger.info("system-monitor запущен (аутентификация ВКЛючена). URL: %s", settings.public_url)
    else:
        logger.warning(
            "system-monitor запущен БЕЗ аутентификации. URL: %s "
            "(задай AUTH_TOKEN в .env, если порт доступен в сети)",
            settings.public_url,
        )
    yield
    logger.info("system-monitor остановлен")


app = FastAPI(title="system-monitor", version="1.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


# --- Безопасность: HTTP-заголовки -----------------------------------------

# CSP разрешает: свои скрипты/стили + Chart.js с jsdelivr; inline-стили (тёмная тема);
# connect-src 'self' — запросы только к своему API.
_CSP = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Добавляет защитные заголовки к каждому ответу."""
    response = await call_next(request)
    if get_settings().security_headers:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault("Content-Security-Policy", _CSP)
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Не даём серверу «упасть»: логируем и отдаём аккуратный JSON 500."""
    logger.exception("Необработанная ошибка на %s: %s", request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


# --- Безопасность: опциональная аутентификация -----------------------------


def require_auth(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None, description="Токен доступа (альтернатива заголовку)"),
) -> None:
    """Опциональная Bearer-аутентификация для /api/*.

    Активна только если задан ``AUTH_TOKEN``. Токен принимается в заголовке
    ``Authorization: Bearer <token>`` либо в query ``?token=<token>`` (удобно
    для браузера). Сравнение выполняется constant-time (защита от тайминг-атак).
    """
    expected = get_settings().auth_token
    if not expected:
        return  # авторизация выключена

    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    elif token:
        provided = token

    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется токен доступа",
            headers={"WWW-Authenticate": "Bearer"},
        )


# --- Модели ответов -------------------------------------------------------


class HealthCheckModel(BaseModel):
    """Одна проверка здоровья системы."""

    name: str
    value: float
    threshold: float
    ok: bool
    penalty: int = Field(default=0)


class HealthResponse(BaseModel):
    """Ответ /api/health."""

    status: str = Field(description="green | yellow | red")
    score: int = Field(ge=0, le=100, description="Health-score 0–100")
    checks: list[HealthCheckModel]


# --- Вспомогательные функции ----------------------------------------------


def _full_snapshot() -> dict:
    """Собирает полный снимок метрик из всех коллекторов."""
    return {
        "cpu": cpu.collect(),
        "memory": memory.collect(),
        "disk": disk.collect(),
        "system": system.collect(),
    }


# --- Роуты ----------------------------------------------------------------
# Эндпоинты объявлены синхронными (`def`), поэтому FastAPI выполняет их в
# threadpool — блокирующие вызовы psutil не тормозят event loop.


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    """HTML-дашборд."""
    return templates.TemplateResponse(
        request,
        "index.html",
        {"public_url": settings.public_url},
    )


@app.get("/api/health", response_model=HealthResponse, dependencies=[Depends(require_auth)])
def api_health() -> dict:
    """Health-score и список проверок."""
    snapshot = _full_snapshot()
    return health.evaluate(snapshot)


@app.get("/api/metrics", dependencies=[Depends(require_auth)])
def api_metrics() -> dict:
    """Полный снимок метрик + health."""
    snapshot = _full_snapshot()
    snapshot["health"] = health.evaluate(snapshot)
    return snapshot


@app.get("/api/metrics/cpu", dependencies=[Depends(require_auth)])
def api_metrics_cpu() -> dict:
    """Метрики CPU."""
    return cpu.collect()


@app.get("/api/metrics/memory", dependencies=[Depends(require_auth)])
def api_metrics_memory() -> dict:
    """Метрики памяти."""
    return memory.collect()


@app.get("/api/metrics/disk", dependencies=[Depends(require_auth)])
def api_metrics_disk() -> dict:
    """Метрики дисков."""
    return disk.collect()


@app.get("/api/metrics/system", dependencies=[Depends(require_auth)])
def api_metrics_system() -> dict:
    """Системные метрики (uptime, процессы, приложения, сеть)."""
    return system.collect()


@app.get("/api/metrics/processes", dependencies=[Depends(require_auth)])
def api_metrics_processes(
    top: int = Query(default=5, ge=1, le=50, description="Размер топ-списка"),
) -> dict:
    """Топ процессов по CPU и по памяти."""
    data = system.collect()
    processes = data["processes"]
    return {
        "count": processes["count"],
        "top": processes["top_cpu"][:top],
        "top_cpu": processes["top_cpu"][:top],
        "top_memory": processes["top_memory"][:top],
    }


@app.get("/api/metrics/apps", dependencies=[Depends(require_auth)])
def api_metrics_apps(
    top: int = Query(default=settings.top_apps, ge=1, le=200, description="Сколько приложений вернуть"),
) -> dict:
    """Запущенные приложения (процессы, сгруппированные по имени)."""
    apps = system.collect_apps()
    return {"count": len(apps), "apps": apps[:top]}


@app.get("/api/metrics/swap", dependencies=[Depends(require_auth)])
def api_metrics_swap() -> dict:
    """Метрики swap-памяти."""
    return {"swap": memory.collect().get("swap")}
