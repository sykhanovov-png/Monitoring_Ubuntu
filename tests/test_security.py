"""Тесты безопасности.

Проверяем защитные HTTP-заголовки, опциональную Bearer-аутентификацию
(/api/*) и валидацию входных параметров.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Сбрасываем кэш настроек до и после теста (чтобы env-переменные подхватились)."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_security_headers_present():
    """Дашборд отдаётся с защитными заголовками."""
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "no-referrer"
    csp = response.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp


def test_api_accessible_without_token_by_default():
    """По умолчанию (AUTH_TOKEN пуст) API доступен без токена."""
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert "score" in body
    assert "checks" in body


def test_api_requires_token_when_enabled(monkeypatch):
    """При заданном AUTH_TOKEN API требует токен (заголовок или query)."""
    monkeypatch.setenv("AUTH_TOKEN", "s3cr3t")
    get_settings.cache_clear()

    with TestClient(app) as client:
        # без токена
        assert client.get("/api/health").status_code == 401
        # неверный токен
        assert client.get("/api/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
        # верный токен в заголовке
        ok_header = client.get("/api/health", headers={"Authorization": "Bearer s3cr3t"})
        assert ok_header.status_code == 200
        # верный токен в query (для браузера)
        ok_query = client.get("/api/health", params={"token": "s3cr3t"})
        assert ok_query.status_code == 200


def test_dashboard_stays_public_with_auth_enabled(monkeypatch):
    """Страница дашборда отдаётся без токена, защищён только API."""
    monkeypatch.setenv("AUTH_TOKEN", "s3cr3t")
    get_settings.cache_clear()

    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/metrics").status_code == 401


def test_top_param_validation():
    """Параметр top валидируется (1..50 / 1..200) -> 422 вне диапазона."""
    with TestClient(app) as client:
        assert client.get("/api/metrics/processes", params={"top": 0}).status_code == 422
        assert client.get("/api/metrics/processes", params={"top": 999}).status_code == 422
        assert client.get("/api/metrics/apps", params={"top": 0}).status_code == 422
        assert client.get("/api/metrics/apps", params={"top": 5}).status_code == 200


def test_unknown_path_returns_404():
    with TestClient(app) as client:
        assert client.get("/api/does-not-exist").status_code == 404
