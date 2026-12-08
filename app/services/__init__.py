"""Сервисный слой — бизнес-логика поверх «сырых» коллекторов.

Здесь живёт расчёт health-score (0–100) и списка проверок ``checks[]``.
"""

from app.services import health

__all__ = ["health"]
