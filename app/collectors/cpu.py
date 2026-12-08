"""Коллектор метрик CPU.

Отдаёт: общую загрузку, загрузку по ядрам, load average (1/5/15) и
температуру (из /sys/class/thermal, с graceful fallback -> None).

Важно: ``psutil.cpu_percent(interval=None)`` не блокирует поток, но первый
вызов всегда возвращает 0.0 — прогрев выполняется в lifespan FastAPI.
"""

from __future__ import annotations

import glob
import logging

import psutil

logger = logging.getLogger(__name__)

# Глоб-паттерн thermal-зон в sysfs (Ubuntu/Linux).
_THERMAL_GLOB = "/sys/class/thermal/thermal_zone*/temp"


def _read_temperature_sysfs() -> float | None:
    """Средняя температура из /sys/class/thermal/thermal_zone*/temp, в °C."""
    readings: list[float] = []
    for path in glob.glob(_THERMAL_GLOB):
        try:
            with open(path, "r", encoding="ascii") as fh:
                raw = fh.read().strip()
            if raw:
                readings.append(int(raw) / 1000.0)
        except (OSError, ValueError) as exc:
            # Зона может отсутствовать/быть недоступной — это не фатально.
            logger.debug("thermal_zone недоступна (%s): %s", path, exc)
    if not readings:
        return None
    return round(sum(readings) / len(readings), 1)


def _read_temperature_psutil() -> float | None:
    """Fallback: средняя температура через psutil.sensors_temperatures()."""
    getter = getattr(psutil, "sensors_temperatures", None)
    if getter is None:
        # На части сборок psutil/Ubuntu этого интерфейса нет — это нормально.
        return None
    try:
        sensors = getter()
    except (OSError, NotImplementedError, RuntimeError, psutil.Error) as exc:
        logger.debug("psutil.sensors_temperatures недоступен: %s", exc)
        return None
    readings = [entry.current for group in sensors.values() for entry in group if entry.current]
    if not readings:
        return None
    return round(sum(readings) / len(readings), 1)


def read_temperature() -> float | None:
    """Температура CPU в °C или None, если сенсоры недоступны."""
    temperature = _read_temperature_sysfs()
    if temperature is not None:
        return temperature
    return _read_temperature_psutil()


def collect() -> dict:
    """Возвращает снимок метрик CPU.

    Общая загрузка считается как среднее по ядрам: вызывать
    ``cpu_percent`` дважды подряд нельзя — второй вызов вернёт ~0,
    так как psutil хранит состояние между вызовами.
    """
    try:
        per_core = psutil.cpu_percent(interval=None, percpu=True)
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.error("Не удалось прочитать cpu_percent: %s", exc)
        per_core = []

    overall = round(sum(per_core) / len(per_core), 1) if per_core else 0.0

    try:
        load1, load5, load15 = psutil.getloadavg()
    except (OSError, AttributeError, psutil.Error) as exc:
        logger.warning("getloadavg недоступен: %s", exc)
        load1 = load5 = load15 = 0.0

    return {
        "percent": overall,
        "per_core": [round(float(value), 1) for value in per_core],
        "count": psutil.cpu_count(logical=True) or 0,
        "physical_count": psutil.cpu_count(logical=False) or 0,
        "load_avg": {
            "1min": round(float(load1), 2),
            "5min": round(float(load5), 2),
            "15min": round(float(load15), 2),
        },
        "temperature_c": read_temperature(),
    }
