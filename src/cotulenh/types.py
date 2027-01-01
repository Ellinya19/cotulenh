"""Core domain enums, board coordinates, terrain masks, and data structures."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntFlag, StrEnum
from types import MappingProxyType
from typing import Final, TypeAlias

BOARD_FILES: Final[int] = 11
BOARD_RANKS: Final[int] = 12
GRID_STRIDE: Final[int] = 16
GRID_SIZE: Final[int] = 256
RANK_SHIFT: Final[int] = 4
FILE_MASK: Final[int] = 0x0F

MIXED_FILE_INDEX: Final[int] = 2
RIVER_FILE_INDICES: Final[frozenset[int]] = frozenset({3, 4})
RIVER_RANK_INDICES: Final[frozenset[int]] = frozenset({5, 6})

FILES: Final[tuple[str, ...]] = tuple("abcdefghijk")
RANKS: Final[tuple[str, ...]] = (
    "12",
    "11",
    "10",
    "9",
    "8",
    "7",
    "6",
    "5",
    "4",
    "3",
    "2",
    "1",
)

Square: TypeAlias = str


class Color(StrEnum):
    RED = "r"
    BLUE = "b"

    def opposite(self) -> Color:
        return Color.BLUE if self is Color.RED else Color.RED


class PieceType(StrEnum):
    COMMANDER = "c"
    INFANTRY = "i"
    TANK = "t"
    MILITIA = "m"
    ENGINEER = "e"
    ARTILLERY = "a"
    ANTI_AIR = "g"
    MISSILE = "s"
    AIR_FORCE = "f"
    NAVY = "n"
    HEADQUARTER = "h"


class Role(StrEnum):
    COMMANDER = "commander"
    INFANTRY = "infantry"
    TANK = "tank"
    MILITIA = "militia"
    ENGINEER = "engineer"
    ARTILLERY = "artillery"
    ANTI_AIR = "anti_air"
    MISSILE = "missile"
    AIR_FORCE = "air_force"
    NAVY = "navy"
    HEADQUARTER = "headquarter"


PIECE_TYPES: Final[tuple[PieceType, ...]] = tuple(PieceType)
ROLES: Final[tuple[Role, ...]] = tuple(Role)
VALID_PIECE_SYMBOLS: Final[frozenset[str]] = frozenset(p.value for p in PieceType)
HEAVY_PIECES: Final[frozenset[PieceType]] = frozenset(
    {PieceType.ARTILLERY, PieceType.ANTI_AIR, PieceType.MISSILE}
)

HEROIC_VALUE_BONUS: Final[int] = 10
PIECE_VALUES: Final[Mapping[PieceType, int]] = MappingProxyType(
    {
        PieceType.INFANTRY: 10,
        PieceType.ENGINEER: 10,
        PieceType.ANTI_AIR: 10,
        PieceType.MILITIA: 10,
        PieceType.TANK: 20,
        PieceType.MISSILE: 20,
        PieceType.ARTILLERY: 30,
        PieceType.AIR_FORCE: 40,
        PieceType.NAVY: 80,
        PieceType.COMMANDER: 100,
        PieceType.HEADQUARTER: 0,
    }
)

SYMBOL_TO_ROLE: Final[Mapping[PieceType, Role]] = MappingProxyType(
    {
        PieceType.COMMANDER: Role.COMMANDER,
        PieceType.INFANTRY: Role.INFANTRY,
        PieceType.TANK: Role.TANK,
        PieceType.MILITIA: Role.MILITIA,
        PieceType.ENGINEER: Role.ENGINEER,
        PieceType.ARTILLERY: Role.ARTILLERY,
        PieceType.ANTI_AIR: Role.ANTI_AIR,
        PieceType.MISSILE: Role.MISSILE,
        PieceType.AIR_FORCE: Role.AIR_FORCE,
        PieceType.NAVY: Role.NAVY,
        PieceType.HEADQUARTER: Role.HEADQUARTER,
    }
)

ROLE_TO_SYMBOL: Final[Mapping[Role, PieceType]] = MappingProxyType(
    {role: symbol for symbol, role in SYMBOL_TO_ROLE.items()}
)

INITIAL_BOARD_FEN: Final[str] = (
    "6c4/1n2fh1hf2/3a2s2a1/2n1gt1tg2/2ie2m2ei/11/11/"
    "2IE2M2EI/2N1GT1TG2/3A2S2A1/1N2FH1HF2/6C4"
)
SIMPLIFIED_BOARD_FEN: Final[str] = (
    "6c4/1n2fh1hf2/3a2s2a1/2n1gt1tg2/2i3m3i/11/11/"
    "2I3M3I/2N1GT1TG2/3A2S2A1/1N2FH1HF2/6C4"
)
DEFAULT_POSITION: Final[str] = f"{INITIAL_BOARD_FEN} {Color.RED.value} - - 0 1"
SIMPLIFIED_POSITION: Final[str] = f"{SIMPLIFIED_BOARD_FEN} {Color.RED.value} - - 0 1"


class MoveFlag(IntFlag):
    NONE = 0
    NORMAL = 1
    CAPTURE = 2
    STAY_CAPTURE = 4
    SUICIDE_CAPTURE = 8
    DEPLOY = 16
    COMBINATION = 32


CAPTURE_MASK: Final[MoveFlag] = (
    MoveFlag.CAPTURE | MoveFlag.STAY_CAPTURE | MoveFlag.SUICIDE_CAPTURE
)

FLAG_CHARS: Final[Mapping[MoveFlag, str]] = MappingProxyType(
    {
        MoveFlag.NORMAL: "n",
        MoveFlag.CAPTURE: "c",
        MoveFlag.STAY_CAPTURE: "s",
        MoveFlag.SUICIDE_CAPTURE: "k",
        MoveFlag.DEPLOY: "d",
        MoveFlag.COMBINATION: "b",
    }
)


def rank(square: int) -> int:
    return square >> RANK_SHIFT


def file(square: int) -> int:
    return square & FILE_MASK


def is_square_on_board(square: int) -> bool:
    r = rank(square)
    f = file(square)
    return 0 <= r < BOARD_RANKS and 0 <= f < BOARD_FILES


def _build_square_map() -> Mapping[Square, int]:
    mapping: dict[Square, int] = {}
    for r, rank_label in enumerate(RANKS):
        for f, file_label in enumerate(FILES):
            mapping[f"{file_label}{rank_label}"] = (r << RANK_SHIFT) | f
    return MappingProxyType(mapping)


SQUARE_MAP: Final[Mapping[Square, int]] = _build_square_map()
VALID_SQUARES: Final[tuple[int, ...]] = tuple(
    sq
    for sq in range(SQUARE_MAP["a12"], SQUARE_MAP["k1"] + 1)
    if is_square_on_board(sq)
)


def _build_terrain_masks() -> tuple[bytes, bytes]:
    navy = bytearray(GRID_SIZE)
    land = bytearray(GRID_SIZE)
    for sq in VALID_SQUARES:
        f = file(sq)
        r = rank(sq)
        is_navy = f <= MIXED_FILE_INDEX or (f in RIVER_FILE_INDICES and r in RIVER_RANK_INDICES)
        navy[sq] = 1 if is_navy else 0
        land[sq] = 1 if f >= MIXED_FILE_INDEX else 0
    return bytes(navy), bytes(land)


_TERRAIN_MASKS: Final[tuple[bytes, bytes]] = _build_terrain_masks()
NAVY_MASK: Final[bytes] = _TERRAIN_MASKS[0]
LAND_MASK: Final[bytes] = _TERRAIN_MASKS[1]


def get_movement_mask(piece_type: PieceType) -> bytes:
    return NAVY_MASK if piece_type is PieceType.NAVY else LAND_MASK


def algebraic(square: int) -> Square:
    if not is_square_on_board(square):
        f = file(square)
        r = rank(square)
        raise ValueError(f"Invalid square index for algebraic conversion: {square} (f={f}, r={r})")
    return f"{FILES[file(square)]}{RANKS[rank(square)]}"


def parse_square(square: Square | int) -> int:
    if isinstance(square, int) and not isinstance(square, bool):
        if not is_square_on_board(square):
            raise ValueError(f"Invalid square index: {square}")
        return square
    if isinstance(square, str):
        sq = SQUARE_MAP.get(square)
        if sq is None:
            raise ValueError(f"Invalid algebraic square: {square!r}")
        return sq
    raise TypeError(f"Expected Square or int, got {type(square).__name__}")


def swap_color(color: Color) -> Color:
    return color.opposite()


def is_digit(char: str) -> bool:
    return len(char) == 1 and "0" <= char <= "9"


@dataclass(slots=True)
class Piece:
    color: Color
    type: PieceType
    carrying: list[Piece] = field(default_factory=list)
    heroic: bool = False


@dataclass(slots=True)
class InternalMove:
    color: Color
    from_square: int
    to_square: int
    piece: Piece
    flags: MoveFlag = MoveFlag.NORMAL
    captured: Piece | None = None
    combined: Piece | None = None


@dataclass(frozen=True, slots=True)
class GameStateMetadata:
    turn: Color
    half_moves: int
    move_number: int
    fen: str


@dataclass(frozen=True, slots=True)
class GameOptions:
    skip_last_guard_promotion: bool = False


AirDefenseForSide: TypeAlias = dict[int, list[int]]
AirDefense: TypeAlias = dict[Color, AirDefenseForSide]
AirDefenseInfluence: TypeAlias = dict[Color, dict[Square, list[Square]]]


__all__ = [
    "BOARD_FILES",
    "BOARD_RANKS",
    "CAPTURE_MASK",
    "DEFAULT_POSITION",
    "FILES",
    "FILE_MASK",
    "FLAG_CHARS",
    "GRID_SIZE",
    "GRID_STRIDE",
    "HEAVY_PIECES",
    "HEROIC_VALUE_BONUS",
    "INITIAL_BOARD_FEN",
    "LAND_MASK",
    "MIXED_FILE_INDEX",
    "NAVY_MASK",
    "PIECE_TYPES",
    "PIECE_VALUES",
    "RANKS",
    "RANK_SHIFT",
    "RIVER_FILE_INDICES",
    "RIVER_RANK_INDICES",
    "ROLES",
    "ROLE_TO_SYMBOL",
    "SIMPLIFIED_BOARD_FEN",
    "SIMPLIFIED_POSITION",
    "SQUARE_MAP",
    "SYMBOL_TO_ROLE",
    "VALID_PIECE_SYMBOLS",
    "VALID_SQUARES",
    "AirDefense",
    "AirDefenseForSide",
    "AirDefenseInfluence",
    "Color",
    "GameOptions",
    "GameStateMetadata",
    "InternalMove",
    "MoveFlag",
    "Piece",
    "PieceType",
    "Role",
    "Square",
    "algebraic",
    "file",
    "get_movement_mask",
    "is_digit",
    "is_square_on_board",
    "parse_square",
    "rank",
    "swap_color",
]
