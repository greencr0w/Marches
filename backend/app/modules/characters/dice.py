"""Dice formulas for rolls made in Marches: NdM, optionally keeping or dropping the highest or
lowest few dice, plus or minus a flat number. "4d6kh3" is four six-sided dice, keep the highest
three. Rolls use the operating system's random source (secrets), never a seeded generator."""

import re
import secrets
from dataclasses import dataclass

FORMULA = re.compile(r"^(\d{1,2})d(\d{1,3})(?:(kh|kl|dh|dl)(\d{1,2}))?(?:([+-])(\d{1,2}))?$")


@dataclass(frozen=True)
class Formula:
    count: int
    sides: int
    keep: str | None  # kh | kl | dh | dl
    keep_n: int
    modifier: int

    def __str__(self) -> str:
        out = f"{self.count}d{self.sides}"
        if self.keep:
            out += f"{self.keep}{self.keep_n}"
        if self.modifier:
            out += f"{self.modifier:+d}"
        return out


def parse(text: str) -> Formula:
    m = FORMULA.match(text.strip().lower().replace(" ", ""))
    if not m:
        raise ValueError("Use a formula like 4d6kh3, 3d6 or 2d6+6")
    count, sides = int(m.group(1)), int(m.group(2))
    keep, keep_n = m.group(3), int(m.group(4) or 0)
    modifier = int(m.group(6) or 0) * (-1 if m.group(5) == "-" else 1)
    if not 1 <= count <= 20 or not 2 <= sides <= 100:
        raise ValueError("Roll 1 to 20 dice of 2 to 100 sides")
    if keep and not 1 <= keep_n < count:
        raise ValueError("Keep or drop fewer dice than you roll")
    return Formula(count, sides, keep, keep_n, modifier)


def die(sides: int) -> int:
    return secrets.randbelow(sides) + 1


def roll(f: Formula) -> dict:
    """One roll: {"dice": all dice in the order rolled, "kept": the dice that count, "total"}."""
    dice = [die(f.sides) for _ in range(f.count)]
    ordered = sorted(dice, reverse=True)
    n = f.keep_n
    kept = {
        None: ordered,
        "kh": ordered[:n],
        "kl": ordered[-n:],
        "dh": ordered[n:],
        "dl": ordered[:-n] if n else ordered,
    }[f.keep]
    return {"dice": dice, "kept": kept, "total": sum(kept) + f.modifier}
