from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from cotulenh.types import (
    BOARD_FILES,
    BOARD_RANKS,
    CAPTURE_MASK,
    DEFAULT_POSITION,
    FILES,
    FLAG_CHARS,
    GRID_SIZE,
    HEAVY_PIECES,
    INITIAL_BOARD_FEN,
    LAND_MASK,
    NAVY_MASK,
    PIECE_TYPES,
    RANKS,
    ROLE_TO_SYMBOL,
    ROLES,
    SQUARE_MAP,
    SYMBOL_TO_ROLE,
    VALID_PIECE_SYMBOLS,
    VALID_SQUARES,
    Color,
    GameOptions,
    GameStateMetadata,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Role,
    algebraic,
    file,
    get_movement_mask,
    is_digit,
    is_square_on_board,
    parse_square,
    rank,
    swap_color,
)


def test_colors_and_swap() -> None:
    assert Color.RED.value == "r"
    assert Color.BLUE.value == "b"
    assert Color.RED.opposite() is Color.BLUE
    assert Color.BLUE.opposite() is Color.RED
    assert swap_color(Color.RED) is Color.BLUE
    assert swap_color(Color.BLUE) is Color.RED


def test_piece_types_roles_and_mappings() -> None:
    assert len(PIECE_TYPES) == 11
    assert len(ROLES) == 11
    assert VALID_PIECE_SYMBOLS == {"c", "i", "t", "m", "e", "a", "g", "s", "f", "n", "h"}
    assert HEAVY_PIECES == frozenset({PieceType.ARTILLERY, PieceType.ANTI_AIR, PieceType.MISSILE})

    for piece_type in PIECE_TYPES:
        role = SYMBOL_TO_ROLE[piece_type]
        assert ROLE_TO_SYMBOL[role] is piece_type

    assert SYMBOL_TO_ROLE[PieceType.ANTI_AIR] is Role.ANTI_AIR
    assert SYMBOL_TO_ROLE[PieceType.MISSILE] is Role.MISSILE
    assert SYMBOL_TO_ROLE[PieceType.AIR_FORCE] is Role.AIR_FORCE


def test_default_fen_constants() -> None:
    expected_board = (
        "6c4/1n2fh1hf2/3a2s2a1/2n1gt1tg2/2ie2m2ei/11/11/"
        "2IE2M2EI/2N1GT1TG2/3A2S2A1/1N2FH1HF2/6C4"
    )
    assert INITIAL_BOARD_FEN == expected_board
    assert DEFAULT_POSITION == f"{expected_board} r - - 0 1"


def test_move_flags_and_chars() -> None:
    assert MoveFlag.NORMAL.value == 1
    assert MoveFlag.CAPTURE.value == 2
    assert MoveFlag.STAY_CAPTURE.value == 4
    assert MoveFlag.SUICIDE_CAPTURE.value == 8
    assert MoveFlag.DEPLOY.value == 16
    assert MoveFlag.COMBINATION.value == 32
    assert CAPTURE_MASK == (MoveFlag.CAPTURE | MoveFlag.STAY_CAPTURE | MoveFlag.SUICIDE_CAPTURE)
    assert FLAG_CHARS == {
        MoveFlag.NORMAL: "n",
        MoveFlag.CAPTURE: "c",
        MoveFlag.STAY_CAPTURE: "s",
        MoveFlag.SUICIDE_CAPTURE: "k",
        MoveFlag.DEPLOY: "d",
        MoveFlag.COMBINATION: "b",
    }


def test_square_map_and_0x88_coordinates() -> None:
    assert len(SQUARE_MAP) == BOARD_FILES * BOARD_RANKS == 132
    assert len(VALID_SQUARES) == 132
    assert tuple(SQUARE_MAP.values()) == VALID_SQUARES

    assert SQUARE_MAP["a12"] == 0x00
    assert SQUARE_MAP["k12"] == 0x0A
    assert SQUARE_MAP["d7"] == 0x53
    assert SQUARE_MAP["e7"] == 0x54
    assert SQUARE_MAP["d6"] == 0x63
    assert SQUARE_MAP["e6"] == 0x64
    assert SQUARE_MAP["a1"] == 0xB0
    assert SQUARE_MAP["k1"] == 0xBA

    for name, sq in SQUARE_MAP.items():
        assert is_square_on_board(sq)
        assert algebraic(sq) == name
        assert parse_square(name) == sq
        assert parse_square(sq) == sq
        assert FILES[file(sq)] == name[0]
        assert RANKS[rank(sq)] == name[1:]


@pytest.mark.parametrize(
    "invalid_sq",
    [-16, -1, 0x0B, 0x0F, 0x1B, 0x5F, 0xBB, 0xC0, 0xFF, 0x100],
)
def test_off_board_squares_rejected(invalid_sq: int) -> None:
    assert not is_square_on_board(invalid_sq)
    with pytest.raises(ValueError, match="Invalid square index"):
        algebraic(invalid_sq)
    with pytest.raises(ValueError, match="Invalid square index"):
        parse_square(invalid_sq)


def test_parse_square_invalid_inputs() -> None:
    for bad_name in ("", "a0", "a13", "l1", "A1", "e15"):
        with pytest.raises(ValueError, match="Invalid algebraic square"):
            parse_square(bad_name)

    with pytest.raises(TypeError):
        parse_square(True)


def test_terrain_masks_match_rules() -> None:
    assert len(NAVY_MASK) == GRID_SIZE
    assert len(LAND_MASK) == GRID_SIZE

    valid_set = set(VALID_SQUARES)
    for sq in range(GRID_SIZE):
        if sq not in valid_set:
            assert NAVY_MASK[sq] == 0
            assert LAND_MASK[sq] == 0

    pure_navy = {algebraic(sq) for sq in VALID_SQUARES if NAVY_MASK[sq] and not LAND_MASK[sq]}
    mixed = {algebraic(sq) for sq in VALID_SQUARES if NAVY_MASK[sq] and LAND_MASK[sq]}
    pure_land = {algebraic(sq) for sq in VALID_SQUARES if not NAVY_MASK[sq] and LAND_MASK[sq]}
    unusable = {algebraic(sq) for sq in VALID_SQUARES if not NAVY_MASK[sq] and not LAND_MASK[sq]}

    assert not unusable
    assert len(pure_navy) == 24
    assert len(mixed) == 16
    assert len(pure_land) == 92

    assert pure_navy == {f"{f}{r}" for f in ("a", "b") for r in RANKS}
    assert mixed == {f"c{r}" for r in RANKS} | {"d6", "e6", "d7", "e7"}

    assert get_movement_mask(PieceType.NAVY) is NAVY_MASK
    for piece_type in PIECE_TYPES:
        if piece_type is not PieceType.NAVY:
            assert get_movement_mask(piece_type) is LAND_MASK


def test_is_digit_ascii_only() -> None:
    for ch in "0123456789":
        assert is_digit(ch)
    for bad in ("", "10", "a", "-", "²"):
        assert not is_digit(bad)


def test_domain_dataclasses() -> None:
    p1 = Piece(color=Color.RED, type=PieceType.TANK)
    p2 = Piece(color=Color.RED, type=PieceType.INFANTRY)
    assert p1.carrying == []
    assert p1.heroic is False
    p1.carrying.append(p2)
    assert p2.carrying == []

    move = InternalMove(
        color=Color.RED,
        from_square=SQUARE_MAP["c3"],
        to_square=SQUARE_MAP["c5"],
        piece=p1,
        flags=MoveFlag.NORMAL | MoveFlag.DEPLOY,
    )
    assert move.captured is None
    assert move.combined is None
    assert MoveFlag.DEPLOY in move.flags

    meta = GameStateMetadata(turn=Color.RED, half_moves=0, move_number=1, fen=DEFAULT_POSITION)
    opts = GameOptions()
    assert opts.skip_last_guard_promotion is False

    with pytest.raises(FrozenInstanceError):
        meta.half_moves = 1  # type: ignore[misc]
