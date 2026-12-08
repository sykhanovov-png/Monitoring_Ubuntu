"""Тесты коллекторов и расчёта health-score.

psutil полностью замокан, поэтому тесты не зависят от окружения и не
трогают реальную машину. Запуск: ``pytest -q``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import pytest

from app.collectors import cpu, disk, memory, system
from app.config import get_settings
from app.services import health


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Сбрасываем кэш настроек до и после каждого теста."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# --- CPU ------------------------------------------------------------------


def test_cpu_collect_structure():
    """collect() отдаёт общую загрузку (среднее по ядрам), ядра, load и temp."""
    with mock.patch("app.collectors.cpu.psutil.cpu_percent", return_value=[10.0, 20.0, 30.0]), \
         mock.patch("app.collectors.cpu.psutil.getloadavg", return_value=(0.5, 0.4, 0.3)), \
         mock.patch("app.collectors.cpu.psutil.cpu_count", return_value=4), \
         mock.patch("app.collectors.cpu.read_temperature", return_value=45.0):
        data = cpu.collect()

    assert data["percent"] == 20.0
    assert data["per_core"] == [10.0, 20.0, 30.0]
    assert data["count"] == 4
    assert data["load_avg"] == {"1min": 0.5, "5min": 0.4, "15min": 0.3}
    assert data["temperature_c"] == 45.0


def test_cpu_temperature_fallback_none(monkeypatch):
    """Если sysfs и psutil-сенсоры недоступны — температура None, без исключений."""
    monkeypatch.setattr("app.collectors.cpu.glob.glob", lambda _pattern: [])
    monkeypatch.setattr("app.collectors.cpu.psutil.sensors_temperatures", lambda: {}, raising=False)
    assert cpu.read_temperature() is None


# --- Memory ---------------------------------------------------------------


def test_memory_collect_bytes():
    """RAM отдаётся в байтах; cached = cached + buffers; swap присутствует."""
    vm = SimpleNamespace(
        total=16 * 1024**3,
        used=8 * 1024**3,
        free=4 * 1024**3,
        available=10 * 1024**3,
        percent=50.0,
        cached=2 * 1024**3,
        buffers=1 * 1024**3,
    )
    swap = SimpleNamespace(total=2 * 1024**3, used=0, free=2 * 1024**3, percent=0.0)
    with mock.patch("app.collectors.memory.psutil.virtual_memory", return_value=vm), \
         mock.patch("app.collectors.memory.psutil.swap_memory", return_value=swap):
        data = memory.collect()

    assert data["total"] == 16 * 1024**3
    assert data["cached"] == 3 * 1024**3
    assert data["percent"] == 50.0
    assert data["swap"]["total"] == 2 * 1024**3


def test_memory_swap_block():
    """swap отдаётся отдельным блоком (для карточки Swap)."""
    vm = SimpleNamespace(total=1, used=1, free=1, available=1, percent=1.0, cached=0, buffers=0)
    swap = SimpleNamespace(total=4 * 1024**3, used=1 * 1024**3, free=3 * 1024**3, percent=25.0)
    with mock.patch("app.collectors.memory.psutil.virtual_memory", return_value=vm), \
         mock.patch("app.collectors.memory.psutil.swap_memory", return_value=swap):
        data = memory.collect()

    assert data["swap"]["total"] == 4 * 1024**3
    assert data["swap"]["used"] == 1 * 1024**3
    assert data["swap"]["free"] == 3 * 1024**3
    assert data["swap"]["percent"] == 25.0


# --- Disk -----------------------------------------------------------------


def test_disk_filters_excluded_filesystems_and_mountpoints(monkeypatch):
    """tmpfs и вложенные в /snap точки монтирования исключаются."""
    monkeypatch.setenv("DISK_EXCLUDE_FSTYPES", "tmpfs,overlay")
    monkeypatch.setenv("DISK_EXCLUDE_MOUNTPOINTS", "/snap")
    get_settings.cache_clear()

    partitions = [
        SimpleNamespace(device="/dev/sda1", mountpoint="/", fstype="ext4"),
        SimpleNamespace(device="tmpfs", mountpoint="/run", fstype="tmpfs"),
        SimpleNamespace(device="/dev/loop0", mountpoint="/snap/core/1234", fstype="squashfs"),
    ]
    usage = SimpleNamespace(total=100, used=50, free=50, percent=50.0)
    counters = SimpleNamespace(read_bytes=1, write_bytes=2, read_count=3, write_count=4)

    monkeypatch.setattr("app.collectors.disk.psutil.disk_partitions", lambda all=False: partitions)
    monkeypatch.setattr("app.collectors.disk.psutil.disk_usage", lambda mp: usage)
    monkeypatch.setattr("app.collectors.disk.psutil.disk_io_counters", lambda perdisk=False: counters)

    data = disk.collect()

    assert [part["mountpoint"] for part in data["partitions"]] == ["/"]
    assert data["io"]["read_bytes"] == 1


# --- System ---------------------------------------------------------------


def test_system_collect_uptime_and_processes(monkeypatch):
    """uptime считается от boot_time, топ-процессы сортируются по CPU."""
    monkeypatch.setattr("app.collectors.system.psutil.boot_time", lambda: 1000.0)
    monkeypatch.setattr("app.collectors.system.time.time", lambda: 1060.0)

    processes = [
        SimpleNamespace(
            info={"pid": 1, "name": "init", "username": "root", "cpu_percent": 1.0, "memory_percent": 0.5}
        ),
        SimpleNamespace(
            info={"pid": 2, "name": "busy", "username": "root", "cpu_percent": 90.0, "memory_percent": 20.0}
        ),
    ]
    monkeypatch.setattr("app.collectors.system.psutil.process_iter", lambda attrs=None: processes)
    monkeypatch.setattr(
        "app.collectors.system.psutil.net_if_stats", lambda: {"lo": SimpleNamespace(isup=True)}
    )
    monkeypatch.setattr("app.collectors.system.psutil.net_io_counters", lambda pernic=False: None)

    data = system.collect()

    assert data["uptime_seconds"] == 60
    assert data["processes"]["count"] == 2
    assert data["processes"]["top_cpu"][0]["pid"] == 2
    assert data["network"]["interfaces_up"] == 1


def test_system_collect_apps_grouping(monkeypatch):
    """collect_apps() группирует процессы по имени и суммирует CPU/RAM."""
    processes = [
        SimpleNamespace(
            info={"pid": 10, "name": "chrome", "username": "u", "cpu_percent": 5.0, "memory_percent": 1.0}
        ),
        SimpleNamespace(
            info={"pid": 11, "name": "chrome", "username": "u", "cpu_percent": 7.0, "memory_percent": 2.0}
        ),
        SimpleNamespace(
            info={"pid": 12, "name": "bash", "username": "u", "cpu_percent": 1.0, "memory_percent": 0.1}
        ),
    ]
    monkeypatch.setattr("app.collectors.system.psutil.process_iter", lambda attrs=None: processes)

    apps = system.collect_apps()
    by_name = {app["name"]: app for app in apps}

    assert by_name["chrome"]["count"] == 2
    assert by_name["chrome"]["cpu_percent"] == 12.0
    assert by_name["chrome"]["memory_percent"] == 3.0
    assert by_name["chrome"]["pids"] == [10, 11]
    assert by_name["bash"]["count"] == 1
    # отсортировано по суммарному CPU по убыванию: chrome (12.0) впереди bash (1.0)
    assert apps[0]["name"] == "chrome"


# --- Health ---------------------------------------------------------------


def test_health_score_with_penalties():
    """Все штрафы суммируются: 30+10+10+10 = 60 -> score 40 (red)."""
    snapshot = {
        "cpu": {"percent": 95.0, "count": 4, "load_avg": {"1min": 10.0}},
        "memory": {"percent": 80.0},
        "disk": {"partitions": [{"percent": 85.0}]},
    }
    result = health.evaluate(snapshot)

    assert result["score"] == 40
    assert result["status"] == "red"
    assert {check["name"] for check in result["checks"]} == {"cpu", "ram", "disk", "load_avg"}


def test_health_score_all_green():
    """Без штрафов score = 100 и статус green."""
    snapshot = {
        "cpu": {"percent": 10.0, "count": 8, "load_avg": {"1min": 0.5}},
        "memory": {"percent": 30.0},
        "disk": {"partitions": [{"percent": 40.0}]},
    }
    result = health.evaluate(snapshot)

    assert result["score"] == 100
    assert result["status"] == "green"
    assert all(check["ok"] for check in result["checks"])
