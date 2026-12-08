"""Расчёт health-score (0–100) и списка проверок ``checks[]``.

Правила штрафов:
    * CPU  > 90% -> -30,  > 70% -> -15
    * RAM  > 90% -> -25,  > 75% -> -10
    * Диск > 90% -> -25,  > 80% -> -10  (берётся самый заполненный раздел)
    * load_avg(1) > 2 * cpu_count -> -10

``checks[]`` содержит элементы ``{name, value, threshold, ok, penalty}``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

# Пороги «критической» границы для отображения в checks.
_CPU_THRESHOLD = 90.0
_RAM_THRESHOLD = 90.0
_DISK_THRESHOLD = 90.0


@dataclass
class Check:
    """Одна проверка здоровья системы."""

    name: str
    value: float
    threshold: float
    ok: bool
    penalty: int


def _cpu_penalty(percent: float) -> int:
    if percent > 90:
        return 30
    if percent > 70:
        return 15
    return 0


def _ram_penalty(percent: float) -> int:
    if percent > 90:
        return 25
    if percent > 75:
        return 10
    return 0


def _disk_penalty(percent: float) -> int:
    if percent > 90:
        return 25
    if percent > 80:
        return 10
    return 0


def _load_penalty(load1: float, cpu_count: int) -> int:
    if cpu_count > 0 and load1 > 2 * cpu_count:
        return 10
    return 0


def _status_for(score: int) -> str:
    """Цветовой статус для фронтенда: green / yellow / red."""
    if score >= 85:
        return "green"
    if score >= 60:
        return "yellow"
    return "red"


def evaluate(snapshot: dict) -> dict:
    """Считает health-score по уже собранному снимку метрик.

    Параметр ``snapshot`` — это результат объединения
    ``cpu.collect()``, ``memory.collect()`` и ``disk.collect()``.
    """
    cpu_data = snapshot.get("cpu", {})
    memory_data = snapshot.get("memory", {})
    disk_data = snapshot.get("disk", {})

    cpu_percent = float(cpu_data.get("percent", 0.0) or 0.0)
    ram_percent = float(memory_data.get("percent", 0.0) or 0.0)
    cpu_count = int(cpu_data.get("count", 0) or 0)
    load1 = float(cpu_data.get("load_avg", {}).get("1min", 0.0) or 0.0)

    partitions = disk_data.get("partitions", []) or []
    disk_percent = max((float(p.get("percent", 0.0) or 0.0) for p in partitions), default=0.0)

    cpu_pen = _cpu_penalty(cpu_percent)
    ram_pen = _ram_penalty(ram_percent)
    disk_pen = _disk_penalty(disk_percent)
    load_pen = _load_penalty(load1, cpu_count)

    checks = [
        Check("cpu", cpu_percent, _CPU_THRESHOLD, cpu_pen == 0, cpu_pen),
        Check("ram", ram_percent, _RAM_THRESHOLD, ram_pen == 0, ram_pen),
        Check("disk", disk_percent, _DISK_THRESHOLD, disk_pen == 0, disk_pen),
        Check("load_avg", load1, float(2 * cpu_count), load_pen == 0, load_pen),
    ]

    penalty = sum(check.penalty for check in checks)
    score = max(0, min(100, 100 - penalty))

    return {
        "score": score,
        "status": _status_for(score),
        "checks": [asdict(check) for check in checks],
    }
