from abc import ABC, abstractmethod
from typing import Any


class Ruleset(ABC):
    """What a game system contributes. Characters (milestone 2) store system data as JSON
    validated here, so adding a system doesn't change the campaign core."""

    key: str
    name: str

    @abstractmethod
    def level_for_xp(self, xp: int) -> int: ...

    @abstractmethod
    def validate_character_data(self, data: dict[str, Any]) -> dict[str, Any]: ...

    def describe(self) -> dict[str, str]:
        return {"key": self.key, "name": self.name}
