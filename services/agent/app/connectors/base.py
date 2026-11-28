from __future__ import annotations

from abc import ABC, abstractmethod

from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource


class BaseConnector(ABC):
    """Unified interface for every marketplace, local brand, or indexed catalog source (Overview §6, B3)."""

    name: str = "base"
    source: ProductSource | None = None

    @property
    def is_enabled(self) -> bool:
        return True

    @abstractmethod
    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        """Search products matching structured intent and return canonical Product items."""
