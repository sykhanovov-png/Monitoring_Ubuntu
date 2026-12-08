"""Коллектор метрик дисков.

Собирает использование по всем точкам монтирования из
``psutil.disk_partitions()`` (с фильтрацией tmpfs/overlay и пр. через .env)
и суммарный I/O read/write.
"""

from __future__ import annotations

import logging

import psutil

from app.config import get_settings

logger = logging.getLogger(__name__)


def _read_io() -> dict | None:
    """Суммарные счётчики дискового ввода-вывода или None."""
    getter = getattr(psutil, "disk_io_counters", None)
    if getter is None:
        return None
    try:
        counters = getter(perdisk=False)
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.warning("disk_io_counters недоступен: %s", exc)
        return None
    if counters is None:
        return None
    return {
        "read_bytes": int(counters.read_bytes),
        "write_bytes": int(counters.write_bytes),
        "read_count": int(counters.read_count),
        "write_count": int(counters.write_count),
    }


def _is_excluded_mountpoint(mountpoint: str, excluded: set[str]) -> bool:
    """Точка монтирования исключена, если совпадает с шаблоном или вложена в него.

    Например, шаблон ``/snap`` исключает и ``/snap``, и ``/snap/core/1234``.
    """
    for prefix in excluded:
        normalized = prefix.rstrip("/")
        if mountpoint == normalized or mountpoint.startswith(normalized + "/"):
            return True
    return False


def collect() -> dict:
    """Возвращает снимок по точкам монтирования и I/O."""
    settings = get_settings()
    excluded_fs = settings.excluded_fstypes
    excluded_mountpoints = settings.excluded_mountpoints

    try:
        partitions_iter = psutil.disk_partitions(all=False)
    except (OSError, RuntimeError, psutil.Error) as exc:
        logger.error("disk_partitions недоступен: %s", exc)
        partitions_iter = []

    partitions: list[dict] = []
    for part in partitions_iter:
        if part.fstype.lower() in excluded_fs or _is_excluded_mountpoint(part.mountpoint, excluded_mountpoints):
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError, psutil.Error) as exc:
            logger.debug("Пропускаю точку монтирования %s: %s", part.mountpoint, exc)
            continue
        partitions.append(
            {
                "device": part.device,
                "mountpoint": part.mountpoint,
                "fstype": part.fstype,
                "total": int(usage.total),
                "used": int(usage.used),
                "free": int(usage.free),
                "percent": round(float(usage.percent), 1),
            }
        )

    return {"partitions": partitions, "io": _read_io()}
