"""Air defense influence bitboards and Air Force penetration checks."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import IntEnum
from types import MappingProxyType
from typing import Final, Protocol

from cotulenh.types import (
    BOARD_FILES,
    BOARD_RANKS,
    GRID_SIZE,
    GRID_STRIDE,
    VALID_SQUARES,
    AirDefense,
    AirDefenseForSide,
    AirDefenseInfluence,
    Color,
    Piece,
    PieceType,
    Square,
    algebraic,
    is_square_on_board,
)

MAX_BIT_INDEX: Final[int] = BOARD_FILES * BOARD_RANKS - 1
MAX_DEFENSE_LEVEL: Final[int] = 4

BASE_AIR_DEFENSE_CONFIG: Final[Mapping[PieceType, int]] = MappingProxyType(
    {
        PieceType.MISSILE: 2,
        PieceType.NAVY: 1,
        PieceType.ANTI_AIR: 1,
    }
)


def _build_bitboard_mappings() -> tuple[tuple[int, ...], tuple[int, ...]]:
    sq_to_bit = [-1] * GRID_SIZE
    bit_to_sq = [0] * (MAX_BIT_INDEX + 1)
    for idx, sq in enumerate(VALID_SQUARES):
        sq_to_bit[sq] = idx
        bit_to_sq[idx] = sq
    return tuple(sq_to_bit), tuple(bit_to_sq)


_BITBOARD_MAPPINGS: Final[tuple[tuple[int, ...], tuple[int, ...]]] = _build_bitboard_mappings()
SQ_TO_BIT_INDEX: Final[tuple[int, ...]] = _BITBOARD_MAPPINGS[0]
BIT_INDEX_TO_SQ: Final[tuple[int, ...]] = _BITBOARD_MAPPINGS[1]


def _build_air_defense_masks() -> tuple[tuple[int, ...], ...]:
    levels: list[tuple[int, ...]] = [()]
    for level in range(1, MAX_DEFENSE_LEVEL + 1):
        level_masks = [0] * (MAX_BIT_INDEX + 1)
        radius_sq = level * level
        for sq in VALID_SQUARES:
            bit_index = SQ_TO_BIT_INDEX[sq]
            mask = 0
            for dx in range(-level, level + 1):
                for dy in range(-level, level + 1):
                    if dx * dx + dy * dy > radius_sq:
                        continue
                    target_sq = sq + dx + dy * GRID_STRIDE
                    if not is_square_on_board(target_sq):
                        continue
                    target_bit = SQ_TO_BIT_INDEX[target_sq]
                    if target_bit != -1:
                        mask |= 1 << target_bit
            level_masks[bit_index] = mask
        levels.append(tuple(level_masks))
    return tuple(levels)


AIR_DEFENSE_MASKS: Final[tuple[tuple[int, ...], ...]] = _build_air_defense_masks()


def bitboard_to_squares(bitboard: int) -> list[int]:
    squares: list[int] = []
    temp = bitboard
    while temp:
        lsb = temp & -temp
        squares.append(BIT_INDEX_TO_SQ[lsb.bit_length() - 1])
        temp ^= lsb
    return squares


def get_air_defense_level(piece_type: PieceType, is_hero: bool) -> int:
    base_level = BASE_AIR_DEFENSE_CONFIG.get(piece_type, 0)
    if base_level <= 0:
        return 0
    return base_level + 1 if is_hero else base_level


def calculate_air_defense_for_square(square: int, level: int) -> list[int]:
    if level <= 0 or level > MAX_DEFENSE_LEVEL:
        return []
    if not (0 <= square < GRID_SIZE):
        return []
    bit_index = SQ_TO_BIT_INDEX[square]
    if bit_index == -1:
        return []
    return bitboard_to_squares(AIR_DEFENSE_MASKS[level][bit_index])


class BoardPieceReader(Protocol):
    def get(self, square: Square | int) -> Piece | None: ...


class AirDefenseProvider(Protocol):
    def get_air_defense(self) -> AirDefense: ...


def _scan_air_defense_pieces(game: BoardPieceReader) -> dict[Color, list[int]]:
    positions: dict[Color, list[int]] = {Color.RED: [], Color.BLUE: []}
    for sq in VALID_SQUARES:
        piece = game.get(sq)
        if piece is not None and piece.type in BASE_AIR_DEFENSE_CONFIG:
            positions[piece.color].append(sq)
    return positions


def _calculate_air_defense_for_side(
    game: BoardPieceReader,
    color: Color,
    positions: Mapping[Color, list[int]],
) -> AirDefenseForSide:
    defense_map: AirDefenseForSide = {}
    for square_index in positions[color]:
        piece = game.get(square_index)
        if piece is None:
            raise RuntimeError(f"Air defense piece not found at square {square_index}")
        level = get_air_defense_level(piece.type, piece.heroic)
        if level <= 0:
            continue
        for protected_sq in calculate_air_defense_for_square(square_index, level):
            defense_map.setdefault(protected_sq, []).append(square_index)
    return defense_map


def update_air_defense(game: BoardPieceReader) -> AirDefense:
    positions = _scan_air_defense_pieces(game)
    return {
        Color.RED: _calculate_air_defense_for_side(game, Color.RED, positions),
        Color.BLUE: _calculate_air_defense_for_side(game, Color.BLUE, positions),
    }


def get_air_defense_influence(game: AirDefenseProvider) -> AirDefenseInfluence:
    influence: AirDefenseInfluence = {Color.RED: {}, Color.BLUE: {}}
    air_defense = game.get_air_defense()
    for color, defense_map in air_defense.items():
        side_influence = influence[color]
        for sq_index, defender_indices in defense_map.items():
            side_influence[algebraic(sq_index)] = [algebraic(idx) for idx in defender_indices]
    return influence


class AirDefenseResult(IntEnum):
    SAFE_PASS = 0
    KAMIKAZE = 1
    DESTROYED = 2


class AirForceMovementChecker:
    __slots__ = (
        "_air_defense",
        "_current_square",
        "_encountered_zones",
        "_moved_out_of_first_zone",
        "_offset",
        "_result",
    )

    def __init__(
        self,
        from_square: int,
        offset: int,
        air_defense: AirDefenseForSide,
    ) -> None:
        self._current_square = from_square
        self._offset = offset
        self._air_defense = air_defense
        self._encountered_zones: set[int] = set()
        self._moved_out_of_first_zone = False
        self._result = AirDefenseResult.SAFE_PASS

    def check(self) -> AirDefenseResult:
        if self._result is AirDefenseResult.DESTROYED:
            return self._result

        self._current_square += self._offset
        defenders = self._air_defense.get(self._current_square)
        if defenders:
            self._encountered_zones.update(defenders)
        elif self._encountered_zones:
            self._moved_out_of_first_zone = True

        zone_count = len(self._encountered_zones)
        if zone_count == 0:
            self._result = AirDefenseResult.SAFE_PASS
        elif zone_count == 1 and not self._moved_out_of_first_zone:
            self._result = AirDefenseResult.KAMIKAZE
        else:
            self._result = AirDefenseResult.DESTROYED

        return self._result


def get_check_air_defense_zone(
    game: AirDefenseProvider,
    from_square: int,
    defense_color: Color,
    offset: int,
    heroic_air_force: bool,
) -> Callable[[], AirDefenseResult]:
    if heroic_air_force:
        return lambda: AirDefenseResult.SAFE_PASS

    air_defense = game.get_air_defense()
    checker = AirForceMovementChecker(from_square, offset, air_defense[defense_color])
    return checker.check


__all__ = [
    "AIR_DEFENSE_MASKS",
    "BASE_AIR_DEFENSE_CONFIG",
    "BIT_INDEX_TO_SQ",
    "MAX_BIT_INDEX",
    "MAX_DEFENSE_LEVEL",
    "SQ_TO_BIT_INDEX",
    "AirDefenseProvider",
    "AirDefenseResult",
    "AirForceMovementChecker",
    "BoardPieceReader",
    "bitboard_to_squares",
    "calculate_air_defense_for_square",
    "get_air_defense_influence",
    "get_air_defense_level",
    "get_check_air_defense_zone",
    "update_air_defense",
]
