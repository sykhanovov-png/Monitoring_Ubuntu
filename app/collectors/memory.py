"""Коллектор метрик оперативной памяти и swap.

Все значения в байтах (кроме ``percent``). Форматирование в ГБ/МБ
делает фронтенд. ``cached`` = cached + buffers (в некоторых сборках
psutil поле отсутствует -> None).
"""

from __future__ import annotations

import logging

import psutil

logger = logging.getLogger(__name__)


def _collect_swap() -> dict | None:
    """Снимок swap-памяти или None, если интерфейс недоступен."""
    getter = getattr(psutil, "swap_memory", None)
    if getter is None:
        return None
    try:
        swap = getter()
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.warning("swap_memory недоступен: %s", exc)
        return None
    return {
        "total": int(swap.total),
        "used": int(swap.used),
        "free": int(swap.free),
        "percent": round(float(swap.percent), 1),
    }


def collect() -> dict:
    """Возвращает снимок RAM и swap."""
    try:
        vm = psutil.virtual_memory()
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.error("virtual_memory недоступен: %s", exc)
        return {
            "total": 0,
            "used": 0,
            "free": 0,
            "available": 0,
            "cached": None,
            "percent": 0.0,
            "swap": None,
        }

    cached: int | None = None
    cached_raw = getattr(vm, "cached", None)
    if cached_raw is not None:
        buffers = getattr(vm, "buffers", 0) or 0
        cached = int(cached_raw) + int(buffers)

    return {
        "total": int(vm.total),
        "used": int(vm.used),
        "free": int(vm.free),
        "available": int(vm.available),
        "cached": cached,
        "percent": round(float(vm.percent), 1),
        "swap": _collect_swap(),
    }
