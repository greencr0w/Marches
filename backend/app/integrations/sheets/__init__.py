"""Character sheet sources: where a character's mechanical data can be imported from.

D&D Beyond is the first provider. Others (Ember Forge, a PDF upload) plug in by subclassing
SheetProvider and adding themselves to the registry below."""

from app.integrations.sheets.base import ParsedSheet, SheetImportError, SheetProvider, SheetSnapshot
from app.integrations.sheets.dndbeyond import DndBeyond

_REGISTRY: dict[str, SheetProvider] = {p.key: p for p in (DndBeyond(),)}


def get_provider(key: str) -> SheetProvider:
    try:
        return _REGISTRY[key]
    except KeyError:
        raise SheetImportError("unknown_provider", f"Unknown sheet source '{key}'", status=400) from None


def available_providers() -> list[SheetProvider]:
    return list(_REGISTRY.values())


__all__ = ["ParsedSheet", "SheetImportError", "SheetProvider", "SheetSnapshot", "available_providers", "get_provider"]
