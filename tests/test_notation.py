from __future__ import annotations

import logging

import pytest

from cotulenh.notation import (
    add_move,
    format_board,
    get_disambiguator,
    infer_piece_type,
    make_san_piece,
    make_san_single_piece,
    move_to_san_lan,
    print_board,
    stripped_san,
)
from cotulenh.types import (
    GRID_SIZE,
    SQUARE_MAP,
    Color,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
)
from tests.helpers import make_move, make_piece


def test_make_san_single_piece() -> None:
    assert make_san_single_piece(make_piece(PieceType.INFANTRY, Color.RED)) == "I"
    assert make_san_single_piece(make_piece(PieceType.TANK, Color.BLUE, heroic=True)) == "+T"
    assert make_san_single_piece(make_piece(PieceType.COMMANDER, Color.RED)) == "C"


def test_make_san_piece_variants() -> None:
    single = make_piece(PieceType.TANK, Color.RED)
    assert make_san_piece(single) == "T"
    assert make_san_piece(single, delimiter=True) == "T"

    tank_inf = make_piece(
        PieceType.TANK, Color.RED, carrying=[make_piece(PieceType.INFANTRY, Color.RED)]
    )
    assert make_san_piece(tank_inf) == "(TI)"
    assert make_san_piece(tank_inf, delimiter=True) == "(T|I)"

    # Matches upstream utils.test.ts multi-piece & heroic cases
    multi_stack = Piece(
        color=Color.RED,
        type=PieceType.TANK,
        carrying=[
            Piece(color=Color.RED, type=PieceType.INFANTRY),
            Piece(color=Color.RED, type=PieceType.COMMANDER),
        ],
    )
    assert make_san_piece(multi_stack, delimiter=True) == "(T|IC)"

    heroic_stack = Piece(
        color=Color.BLUE,
        type=PieceType.TANK,
        heroic=True,
        carrying=[
            Piece(color=Color.BLUE, type=PieceType.INFANTRY, heroic=True),
            Piece(color=Color.BLUE, type=PieceType.COMMANDER),
        ],
    )
    assert make_san_piece(heroic_stack, delimiter=True) == "(+T|+IC)"

    mixed_heroic = Piece(
        color=Color.RED,
        type=PieceType.TANK,
        carrying=[
            Piece(color=Color.RED, type=PieceType.INFANTRY),
            Piece(color=Color.RED, type=PieceType.COMMANDER, heroic=True),
        ],
    )
    assert make_san_piece(mixed_heroic, delimiter=True) == "(T|I+C)"


def test_stripped_san() -> None:
    assert stripped_san("Ic6") == "Ic6"
    assert stripped_san("(TI)c6+") == "c6"
    assert stripped_san("A2_b2#?!") == "A2_b2"
    assert stripped_san("+T&e6!!") == "+T&e6"


def test_infer_piece_type() -> None:
    assert infer_piece_type("Ic6") is PieceType.INFANTRY
    assert infer_piece_type("+Te5") is PieceType.TANK
    assert infer_piece_type("g3") is PieceType.ANTI_AIR
    assert infer_piece_type("S_d5") is PieceType.MISSILE
    assert infer_piece_type("") is None
    assert infer_piece_type("+") is None
    assert infer_piece_type("Z5") is None
    assert infer_piece_type("+Z5") is None


def test_get_disambiguator_cases() -> None:
    artillery = make_piece(PieceType.ARTILLERY, Color.RED)
    tank = make_piece(PieceType.TANK, Color.RED)

    # No ambiguity when only one piece of that type targets square
    m_single = make_move(artillery, from_square=SQUARE_MAP["d2"], to_square=SQUARE_MAP["b2"])
    m_other_type = make_move(tank, from_square=SQUARE_MAP["d4"], to_square=SQUARE_MAP["b2"])
    assert get_disambiguator(m_single, [m_single, m_other_type]) == ""

    # Same rank, different files -> file disambiguator
    m_d4 = make_move(artillery, from_square=SQUARE_MAP["d4"], to_square=SQUARE_MAP["e4"])
    m_f4 = make_move(artillery, from_square=SQUARE_MAP["f4"], to_square=SQUARE_MAP["e4"])
    assert get_disambiguator(m_d4, [m_d4, m_f4]) == "d"
    assert get_disambiguator(m_f4, [m_d4, m_f4]) == "f"

    # Same file, different ranks -> rank char disambiguator
    m_d2 = make_move(artillery, from_square=SQUARE_MAP["d2"], to_square=SQUARE_MAP["b2"])
    m_d4_b2 = make_move(artillery, from_square=SQUARE_MAP["d4"], to_square=SQUARE_MAP["b2"])
    assert get_disambiguator(m_d2, [m_d2, m_d4_b2]) == "2"
    assert get_disambiguator(m_d4_b2, [m_d2, m_d4_b2]) == "4"

    # Upstream charAt(1) parity on two-digit rank
    m_d10 = make_move(artillery, from_square=SQUARE_MAP["d10"], to_square=SQUARE_MAP["d8"])
    m_d6 = make_move(artillery, from_square=SQUARE_MAP["d6"], to_square=SQUARE_MAP["d8"])
    assert get_disambiguator(m_d10, [m_d10, m_d6]) == "1"

    # Same rank AND same file ambiguity -> full algebraic square
    m_center = make_move(artillery, from_square=SQUARE_MAP["d4"], to_square=SQUARE_MAP["e5"])
    m_same_file = make_move(artillery, from_square=SQUARE_MAP["d6"], to_square=SQUARE_MAP["e5"])
    m_same_rank = make_move(artillery, from_square=SQUARE_MAP["f4"], to_square=SQUARE_MAP["e5"])
    assert get_disambiguator(m_center, [m_center, m_same_file, m_same_rank]) == "d4"


@pytest.mark.parametrize(
    ("piece", "from_alg", "to_alg", "flags", "expected_san", "expected_lan"),
    [
        (make_piece(PieceType.ENGINEER), "d5", "d6", MoveFlag.NORMAL, "Ed6", "Ed5d6"),
        (make_piece(PieceType.TANK, heroic=True), "e4", "e5", MoveFlag.NORMAL, "+Te5", "+Te4e5"),
        (make_piece(PieceType.INFANTRY), "c5", "c6", MoveFlag.CAPTURE, "Ixc6", "Ic5xc6"),
        (make_piece(PieceType.ARTILLERY), "d2", "b2", MoveFlag.STAY_CAPTURE, "A_b2", "Ad2_b2"),
        (make_piece(PieceType.AIR_FORCE), "e1", "e5", MoveFlag.SUICIDE_CAPTURE, "F@e5", "Fe1@e5"),
        (make_piece(PieceType.TANK), "e5", "e6", MoveFlag.COMBINATION, "T&e6", "Te5&e6"),
        (
            make_piece(PieceType.TANK, heroic=True),
            "e5",
            "e6",
            MoveFlag.COMBINATION,
            "+T&e6",
            "+Te5&e6",
        ),
        (make_piece(PieceType.INFANTRY), "c2", "c3", MoveFlag.DEPLOY, "I>c3", "Ic2>c3"),
        (
            make_piece(PieceType.INFANTRY),
            "c2",
            "c3",
            MoveFlag.DEPLOY | MoveFlag.CAPTURE,
            "I>xc3",
            "Ic2>xc3",
        ),
        (
            make_piece(PieceType.ARTILLERY),
            "d2",
            "b2",
            MoveFlag.DEPLOY | MoveFlag.STAY_CAPTURE,
            "A>_b2",
            "Ad2>_b2",
        ),
        (
            make_piece(PieceType.AIR_FORCE),
            "c3",
            "c5",
            MoveFlag.DEPLOY | MoveFlag.SUICIDE_CAPTURE,
            "F>@c5",
            "Fc3>@c5",
        ),
        (
            make_piece(PieceType.TANK),
            "c3",
            "c5",
            MoveFlag.DEPLOY | MoveFlag.COMBINATION,
            "T>&c5",
            "Tc3>&c5",
        ),
    ],
)
def test_move_to_san_lan_flags(
    piece: Piece,
    from_alg: str,
    to_alg: str,
    flags: MoveFlag,
    expected_san: str,
    expected_lan: str,
) -> None:
    move = make_move(
        piece,
        from_square=SQUARE_MAP[from_alg],
        to_square=SQUARE_MAP[to_alg],
        flags=flags,
    )
    assert move_to_san_lan(move) == (expected_san, expected_lan)


def test_move_to_san_lan_with_disambiguation() -> None:
    artillery = make_piece(PieceType.ARTILLERY)
    m1 = make_move(
        artillery,
        from_square=SQUARE_MAP["d2"],
        to_square=SQUARE_MAP["b2"],
        flags=MoveFlag.STAY_CAPTURE,
    )
    m2 = make_move(
        artillery,
        from_square=SQUARE_MAP["d4"],
        to_square=SQUARE_MAP["b2"],
        flags=MoveFlag.STAY_CAPTURE,
    )
    assert move_to_san_lan(m1, [m1, m2]) == ("A2_b2", "Ad2_b2")
    assert move_to_san_lan(m2, [m1, m2]) == ("A4_b2", "Ad4_b2")


def test_add_move_populates_captured_and_combined_by_flags() -> None:
    moves: list[InternalMove] = []
    mover = make_piece(PieceType.TANK, Color.RED)
    other = make_piece(PieceType.INFANTRY, Color.BLUE)
    ally = make_piece(PieceType.INFANTRY, Color.RED)

    add_move(moves, Color.RED, SQUARE_MAP["e4"], SQUARE_MAP["e5"], mover)
    add_move(
        moves,
        Color.RED,
        SQUARE_MAP["e4"],
        SQUARE_MAP["e5"],
        mover,
        other_piece=other,
        flags=MoveFlag.CAPTURE,
    )
    add_move(
        moves,
        Color.RED,
        SQUARE_MAP["e4"],
        SQUARE_MAP["e5"],
        mover,
        other_piece=ally,
        flags=MoveFlag.COMBINATION,
    )

    assert moves[0].captured is None and moves[0].combined is None
    assert moves[1].captured is other and moves[1].combined is None
    assert moves[2].captured is None and moves[2].combined is ally


def test_format_and_print_board(caplog: pytest.LogCaptureFixture) -> None:
    board_dict: dict[int, Piece | None] = {
        SQUARE_MAP["f6"]: make_piece(PieceType.TANK, Color.RED, heroic=True),
        SQUARE_MAP["a1"]: make_piece(PieceType.NAVY, Color.BLUE),
    }
    plain = format_board(board_dict, ansi=False)
    assert "Current Board:" in plain
    assert "+T" in plain
    assert " N" in plain
    assert "   ---------------------------------" in plain
    assert plain.endswith("    a  b  c  d  e  f  g  h  i  j  k")

    colored = format_board(board_dict, ansi=True)
    assert "\x1b[43m" in colored  # Occupied bridge square f6
    assert "\x1b[47m" in colored  # Empty bridge squares
    assert "\x1b[31m" in colored  # Red foreground
    assert "\x1b[34m" in colored  # Blue foreground

    # Sequence board support (256-slot array)
    board_list: list[Piece | None] = [None] * GRID_SIZE
    board_list[SQUARE_MAP["g1"]] = make_piece(PieceType.COMMANDER, Color.RED)
    assert " C" in format_board(board_list, ansi=False)

    with caplog.at_level(logging.INFO, logger="cotulenh"):
        print_board(board_dict, ansi=False)
    assert any("Current Board:" in rec.message for rec in caplog.records)
