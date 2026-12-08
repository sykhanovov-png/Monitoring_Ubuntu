"""Коллекторы метрик.

Каждый модуль предоставляет чистую функцию ``collect() -> dict`` без
глобального состояния — это упрощает тестирование (mock psutil) и
позволяет собирать снимок метрик по частям.
"""

from app.collectors import cpu, disk, memory, system

__all__ = ["cpu", "disk", "memory", "system"]
