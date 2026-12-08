"""Тесты отказоустойчивости.

Проверяем, что при сбоях psutil (OSError, psutil.Error, PermissionError)
коллекторы и health-score не падают, а возвращают корректную структуру.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import psutil

from app.collectors import cpu, disk, memory, system
from app.services import health


def test_cpu_collect_survives_errors():
    """cpu_percent/getloadavg падают, cpu_count = None — отдаём нули."""
    with mock.patch("app.collectors.cpu.psutil.cpu_percent", side_effect=OSError("boom")), \
         mock.patch("app.collectors.cpu.psutil.getloadavg", side_effect=OSError("boom")), \
         mock.patch("app.collectors.cpu.psutil.cpu_count", return_value=None), \
         mock.patch("app.collectors.cpu.read_temperature", return_value=None):
        data = cpu.collect()

    assert data["percent"] == 0.0
    assert data["per_core"] == []
    assert data["count"] == 0
    assert data["physical_count"] == 0
    assert data["load_avg"] == {"1min": 0.0, "5min": 0.0, "15min": 0.0}


def test_cpu_collect_survives_psutil_error():
    """psutil.Error (базовый класс psutil) тоже перехватывается."""
    with mock.patch("app.collectors.cpu.psutil.cpu_percent", side_effect=psutil.Error("x")), \
         mock.patch("app.collectors.cpu.psutil.getloadavg", return_value=(0.0, 0.0, 0.0)), \
         mock.patch("app.collectors.cpu.psutil.cpu_count", return_value=2), \
         mock.patch("app.collectors.cpu.read_temperature", return_value=None):
        data = cpu.collect()

    assert data["percent"] == 0.0
    assert data["count"] == 2


def test_memory_collect_survives_error():
    """virtual_memory недоступен — нулевая структура, без исключения."""
    with mock.patch("app.collectors.memory.psutil.virtual_memory", side_effect=OSError("boom")):
        data = memory.collect()

    assert data["total"] == 0
    assert data["percent"] == 0.0
    assert data["swap"] is None


def test_disk_collect_survives_errors(monkeypatch):
    """disk_partitions и disk_io_counters падают — пустые данные."""
    monkeypatch.setattr(
        "app.collectors.disk.psutil.disk_partitions", mock.Mock(side_effect=OSError("boom"))
    )
    monkeypatch.setattr(
        "app.collectors.disk.psutil.disk_io_counters", mock.Mock(side_effect=OSError("boom"))
    )
    data = disk.collect()

    assert data["partitions"] == []
    assert data["io"] is None


def test_disk_skips_unreadable_mountpoint(monkeypatch):
    """Нечитаемая точка монтирования (PermissionError) пропускается."""
    monkeypatch.setattr(
        "app.collectors.disk.psutil.disk_partitions",
        lambda all=False: [SimpleNamespace(device="/dev/x", mountpoint="/root-only", fstype="ext4")],
    )
    monkeypatch.setattr(
        "app.collectors.disk.psutil.disk_usage", mock.Mock(side_effect=PermissionError("denied"))
    )
    monkeypatch.setattr("app.collectors.disk.psutil.disk_io_counters", lambda perdisk=False: None)

    data = disk.collect()
    assert data["partitions"] == []


def test_system_collect_survives_process_and_net_errors(monkeypatch):
    """process_iter и net_if_stats падают — счётчики нулевые, без исключения."""
    monkeypatch.setattr("app.collectors.system.psutil.boot_time", lambda: 1000.0)
    monkeypatch.setattr("app.collectors.system.time.time", lambda: 1000.0)
    monkeypatch.setattr(
        "app.collectors.system.psutil.process_iter", mock.Mock(side_effect=OSError("boom"))
    )
    monkeypatch.setattr(
        "app.collectors.system.psutil.net_if_stats", mock.Mock(side_effect=OSError("boom"))
    )
    monkeypatch.setattr("app.collectors.system.psutil.net_io_counters", lambda pernic=False: None)

    data = system.collect()
    assert data["processes"]["count"] == 0
    assert data["apps"] == []
    assert data["apps_total"] == 0
    assert data["network"]["interfaces_total"] == 0


def test_health_survives_empty_snapshot():
    """Пустой снимок не роняет health-score (все значения по умолчанию)."""
    result = health.evaluate({})
    assert result["score"] == 100
    assert result["status"] == "green"
    assert {check["name"] for check in result["checks"]} == {"cpu", "ram", "disk", "load_avg"}
