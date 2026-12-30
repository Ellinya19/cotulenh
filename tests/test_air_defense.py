from __future__ import annotations

import pytest

from cotulenh.air_defense import (
    AirDefenseResult,
    calculate_air_defense_for_square,
    get_air_defense_influence,
    get_air_defense_level,
    get_check_air_defense_zone,
    update_air_defense,
)
from cotulenh.types import (
    SQUARE_MAP,
    AirDefense,
    Color,
    Piece,
    PieceType,
    Square,
    parse_square,
)
from tests.helpers import make_piece


class _StubBoard:
    def __init__(self, pieces: dict[Square, Piece] | None = None) -> None:
        self._pieces: dict[int, Piece] = {
            SQUARE_MAP[sq]: piece for sq, piece in (pieces or {}).items()
        }
        self._air_defense: AirDefense = update_air_defense(self)

    def put(self, piece: Piece, square: Square) -> None:
        self._pieces[SQUARE_MAP[square]] = piece
        self._air_defense = update_air_defense(self)

    def get(self, square: Square | int) -> Piece | None:
        return self._pieces.get(parse_square(square))

    def get_air_defense(self) -> AirDefense:
        return self._air_defense


def test_air_defense_levels() -> None:
    assert get_air_defense_level(PieceType.MISSILE, False) == 2
    assert get_air_defense_level(PieceType.MISSILE, True) == 3
    assert get_air_defense_level(PieceType.ANTI_AIR, False) == 1
    assert get_air_defense_level(PieceType.ANTI_AIR, True) == 2
    assert get_air_defense_level(PieceType.NAVY, False) == 1
    assert get_air_defense_level(PieceType.NAVY, True) == 2
    assert get_air_defense_level(PieceType.INFANTRY, False) == 0
    assert get_air_defense_level(PieceType.INFANTRY, True) == 0


def test_calculate_air_defense_for_square_geometry() -> None:
    assert calculate_air_defense_for_square(SQUARE_MAP["g6"], 0) == []
    assert calculate_air_defense_for_square(SQUARE_MAP["g6"], 5) == []
    assert calculate_air_defense_for_square(-1, 1) == []
    assert calculate_air_defense_for_square(0x0F, 1) == []

    lvl1 = calculate_air_defense_for_square(SQUARE_MAP["g6"], 1)
    assert len(lvl1) == 5
    assert set(lvl1) == {
        SQUARE_MAP["g6"],
        SQUARE_MAP["g5"],
        SQUARE_MAP["g7"],
        SQUARE_MAP["f6"],
        SQUARE_MAP["h6"],
    }

    assert len(calculate_air_defense_for_square(SQUARE_MAP["g6"], 2)) == 13
    assert len(calculate_air_defense_for_square(SQUARE_MAP["g6"], 3)) == 29

    side = calculate_air_defense_for_square(SQUARE_MAP["g1"], 1)
    assert set(side) == {
        SQUARE_MAP["g1"],
        SQUARE_MAP["g2"],
        SQUARE_MAP["f1"],
        SQUARE_MAP["h1"],
    }

    corner_bottom = calculate_air_defense_for_square(SQUARE_MAP["k1"], 2)
    assert set(corner_bottom) == {
        SQUARE_MAP["k1"],
        SQUARE_MAP["i1"],
        SQUARE_MAP["j1"],
        SQUARE_MAP["k2"],
        SQUARE_MAP["k3"],
        SQUARE_MAP["j2"],
    }

    corner_top = calculate_air_defense_for_square(SQUARE_MAP["k12"], 2)
    assert set(corner_top) == {
        SQUARE_MAP["k12"],
        SQUARE_MAP["i12"],
        SQUARE_MAP["j12"],
        SQUARE_MAP["k11"],
        SQUARE_MAP["k10"],
        SQUARE_MAP["j11"],
    }


def test_update_air_defense_maps_and_influence() -> None:
    empty = _StubBoard()
    ad_empty = update_air_defense(empty)
    assert ad_empty[Color.RED] == {}
    assert ad_empty[Color.BLUE] == {}

    board = _StubBoard({"c5": make_piece(PieceType.ANTI_AIR, Color.RED)})
    ad_single = update_air_defense(board)
    assert len(ad_single[Color.RED]) == 5
    for target in ("c5", "c6", "c4", "b5", "d5"):
        assert SQUARE_MAP["c5"] in ad_single[Color.RED][SQUARE_MAP[target]]

    heroic_board = _StubBoard({"c5": make_piece(PieceType.ANTI_AIR, Color.RED, heroic=True)})
    assert len(update_air_defense(heroic_board)[Color.RED]) == 13

    overlap_board = _StubBoard(
        {
            "c5": make_piece(PieceType.ANTI_AIR, Color.RED),
            "c6": make_piece(PieceType.ANTI_AIR, Color.RED),
        }
    )
    ad_overlap = update_air_defense(overlap_board)
    assert set(ad_overlap[Color.RED][SQUARE_MAP["c5"]]) == {SQUARE_MAP["c5"], SQUARE_MAP["c6"]}
    assert set(ad_overlap[Color.RED][SQUARE_MAP["c6"]]) == {SQUARE_MAP["c5"], SQUARE_MAP["c6"]}
    assert SQUARE_MAP["c5"] in ad_overlap[Color.RED][SQUARE_MAP["d5"]]
    assert SQUARE_MAP["c6"] in ad_overlap[Color.RED][SQUARE_MAP["d6"]]

    influence = get_air_defense_influence(overlap_board)
    assert set(influence[Color.RED]["c5"]) == {"c5", "c6"}

    infantry_board = _StubBoard({"c5": make_piece(PieceType.INFANTRY, Color.RED)})
    assert update_air_defense(infantry_board)[Color.RED] == {}


def test_air_force_movement_checker_zones() -> None:
    # Single Blue Anti-Air at e5 protects e4, e5, e6, d5, f5
    board = _StubBoard({"e5": make_piece(PieceType.ANTI_AIR, Color.BLUE)})

    # Fly north from e3 -> e4 (enter zone) -> e5 (same zone) -> e6 (same zone) -> e7 (exit!)
    check_north = get_check_air_defense_zone(
        board,
        from_square=SQUARE_MAP["e3"],
        defense_color=Color.BLUE,
        offset=-16,
        heroic_air_force=False,
    )
    assert check_north() is AirDefenseResult.KAMIKAZE  # e4
    assert check_north() is AirDefenseResult.KAMIKAZE  # e5
    assert check_north() is AirDefenseResult.KAMIKAZE  # e6
    assert check_north() is AirDefenseResult.DESTROYED  # e7: exited zone -> destroyed
    assert check_north() is AirDefenseResult.DESTROYED  # stays destroyed

    # Heroic Air Force ignores all defense zones
    check_heroic = get_check_air_defense_zone(
        board,
        from_square=SQUARE_MAP["e3"],
        defense_color=Color.BLUE,
        offset=-16,
        heroic_air_force=True,
    )
    for _ in range(4):
        assert check_heroic() is AirDefenseResult.SAFE_PASS

    # Overlapping zones from two defenders -> DESTROYED immediately upon entering second zone
    board.put(make_piece(PieceType.ANTI_AIR, Color.BLUE), "e6")
    check_double = get_check_air_defense_zone(
        board,
        from_square=SQUARE_MAP["e3"],
        defense_color=Color.BLUE,
        offset=-16,
        heroic_air_force=False,
    )
    assert check_double() is AirDefenseResult.KAMIKAZE  # e4: only e5 covers
    assert check_double() is AirDefenseResult.DESTROYED  # e5: covered by e5 and e6

    # Path outside any defense zone -> SAFE_PASS
    check_safe = get_check_air_defense_zone(
        board,
        from_square=SQUARE_MAP["h2"],
        defense_color=Color.BLUE,
        offset=-16,
        heroic_air_force=False,
    )
    assert check_safe() is AirDefenseResult.SAFE_PASS
    assert check_safe() is AirDefenseResult.SAFE_PASS


@pytest.mark.parametrize("sq", [SQUARE_MAP["a12"], SQUARE_MAP["e6"], SQUARE_MAP["k1"]])
def test_defense_always_includes_origin_square(sq: int) -> None:
    for level in (1, 2, 3, 4):
        assert sq in calculate_air_defense_for_square(sq, level)
