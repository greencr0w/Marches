"""Axial hex coordinates. See https://www.redblobgames.com/grids/hexagons/ for the maths."""

AXIAL_DIRECTIONS = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]


def neighbours(q: int, r: int) -> list[tuple[int, int]]:
    return [(q + dq, r + dr) for dq, dr in AXIAL_DIRECTIONS]


def distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    dq, dr = a[0] - b[0], a[1] - b[1]
    return (abs(dq) + abs(dr) + abs(dq + dr)) // 2


def offset_to_axial(col: int, row: int, orientation: str) -> tuple[int, int]:
    """odd-r layout for pointy-top maps, odd-q for flat-top maps."""
    if orientation == "pointy":
        return col - (row - (row & 1)) // 2, row
    return col, row - (col - (col & 1)) // 2


def axial_to_offset(q: int, r: int, orientation: str) -> tuple[int, int]:
    if orientation == "pointy":
        return q + (r - (r & 1)) // 2, r
    return q, r + (q - (q & 1)) // 2


def in_bounds(q: int, r: int, orientation: str, cols: int, rows: int) -> bool:
    col, row = axial_to_offset(q, r, orientation)
    return 0 <= col < cols and 0 <= row < rows
