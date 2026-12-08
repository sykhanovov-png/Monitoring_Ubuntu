"""Коллектор системных метрик.

Uptime, количество процессов, топ-5 по CPU/RAM, список запущенных
приложений (процессы, сгруппированные по имени) и статус сети.
"""

from __future__ import annotations

import logging
import socket
import time

import psutil

from app.config import get_settings

logger = logging.getLogger(__name__)

# Атрибуты, запрашиваемые у каждого процесса за один проход.
_PROC_ATTRS = ["pid", "name", "username", "cpu_percent", "memory_percent"]
# Сколько PID хранить для одного приложения (для отображения в UI).
_MAX_PIDS_PER_APP = 10


def _safe_hostname() -> str:
    """Имя хоста или 'unknown', если получить не удалось."""
    try:
        return socket.gethostname()
    except OSError as exc:
        logger.debug("Не удалось получить hostname: %s", exc)
        return "unknown"


def _scan_processes() -> tuple[list[dict], list[dict]]:
    """Один проход по процессам.

    Возвращает ``(processes, apps)``:
    * ``processes`` — плоский список процессов;
    * ``apps`` — те же процессы, сгруппированные по имени (name), с
      суммарными ``cpu_percent`` / ``memory_percent`` и списком PID.
    """
    processes: list[dict] = []
    apps: dict[str, dict] = {}

    try:
        for proc in psutil.process_iter(_PROC_ATTRS):
            info = proc.info
            name = info.get("name") or "?"
            pid = info.get("pid")
            cpu = round(float(info.get("cpu_percent") or 0.0), 1)
            mem = round(float(info.get("memory_percent") or 0.0), 1)

            processes.append(
                {
                    "pid": pid,
                    "name": name,
                    "username": info.get("username") or "",
                    "cpu_percent": cpu,
                    "memory_percent": mem,
                }
            )

            app = apps.setdefault(
                name,
                {
                    "name": name,
                    "count": 0,
                    "cpu_percent": 0.0,
                    "memory_percent": 0.0,
                    "pids": [],
                },
            )
            app["count"] += 1
            app["cpu_percent"] += cpu
            app["memory_percent"] += mem
            if pid is not None and len(app["pids"]) < _MAX_PIDS_PER_APP:
                app["pids"].append(pid)
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.error("process_iter недоступен: %s", exc)

    app_list = sorted(
        apps.values(),
        key=lambda item: (item["cpu_percent"], item["memory_percent"]),
        reverse=True,
    )
    for app in app_list:
        app["cpu_percent"] = round(app["cpu_percent"], 1)
        app["memory_percent"] = round(app["memory_percent"], 1)

    return processes, app_list


def collect_apps() -> list[dict]:
    """Список запущенных приложений (процессы, сгруппированные по имени).

    Отсортирован по суммарному CPU, затем по памяти (по убыванию).
    """
    _, apps = _scan_processes()
    return apps


def _collect_network() -> dict:
    """Агрегированная статистика сети и число поднятых интерфейсов."""
    result: dict = {
        "bytes_sent": 0,
        "bytes_recv": 0,
        "packets_sent": 0,
        "packets_recv": 0,
        "interfaces_up": 0,
        "interfaces_total": 0,
    }
    try:
        stats = psutil.net_if_stats()
        result["interfaces_total"] = len(stats)
        result["interfaces_up"] = sum(1 for item in stats.values() if item.isup)
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.warning("net_if_stats недоступен: %s", exc)

    try:
        io = psutil.net_io_counters(pernic=False)
        if io is not None:
            result.update(
                {
                    "bytes_sent": int(io.bytes_sent),
                    "bytes_recv": int(io.bytes_recv),
                    "packets_sent": int(io.packets_sent),
                    "packets_recv": int(io.packets_recv),
                }
            )
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.warning("net_io_counters недоступен: %s", exc)
    return result


def prime_processes() -> None:
    """Прогрев счётчиков процессов.

    Первый ``cpu_percent`` процесса всегда 0.0, поэтому заранее просим
    psutil зафиксировать начальные значения — тогда первый реальный снимок
    уже покажет осмысленный топ.
    """
    try:
        for proc in psutil.process_iter(["pid"]):
            try:
                proc.cpu_percent(interval=None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.debug("Не удалось прогреть процессы: %s", exc)


def collect() -> dict:
    """Возвращает снимок системных метрик."""
    settings = get_settings()

    try:
        boot_time = psutil.boot_time()
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.error("boot_time недоступен: %s", exc)
        boot_time = time.time()

    uptime_seconds = max(0, int(time.time() - boot_time))

    processes, apps = _scan_processes()
    top_cpu = sorted(processes, key=lambda p: p["cpu_percent"], reverse=True)[: settings.top_processes]
    top_memory = sorted(processes, key=lambda p: p["memory_percent"], reverse=True)[: settings.top_processes]

    return {
        "hostname": _safe_hostname(),
        "boot_time": boot_time,
        "uptime_seconds": uptime_seconds,
        "processes": {
            "count": len(processes),
            "top_cpu": top_cpu,
            "top_memory": top_memory,
        },
        "apps": apps[: settings.top_apps],
        "apps_total": len(apps),
        "network": _collect_network(),
    }
