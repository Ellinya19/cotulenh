from __future__ import annotations

import pytest

from cotulenh.errors import CotulenhError, ErrorCode
from cotulenh.game import CoTuLenh, MoveInput, validate_fen_string
from cotulenh.types import (
    DEFAULT_POSITION,
    SQUARE_MAP,
    Color,
    Piece,
    PieceType,
)
from tests.helpers import find_move, make_piece, setup_game_basic


def test_default_position_roundtrip_and_basic_moves() -> None:
    game = CoTuLenh()
    assert game.fen() == DEFAULT_POSITION
    assert game.turn() is Color.RED
    assert game.move_number() == 1
    assert game.half_moves() == 0
    assert not game.is_game_over()

    board = game.board()
    assert len(board) == 12
    assert all(len(row) == 11 for row in board)
    assert board[11][6] is not None and board[11][6].type is PieceType.COMMANDER

    red_c5 = game.moves(square="c5")
    assert "Ic6" in red_c5
    assert game.legal_moves(square="c5") == red_c5
    assert game.legal_moves(square="c5", verbose=True) == game.moves(square="c5", verbose=True)
    assert game.moves(square="c8") == []

    res = game.move({"from": "c5", "to": "c6"})
    assert res is not None and res.san == "Ic6" and res.completed
    assert game.turn() is Color.BLUE
    assert "Ic7" in game.moves(square="c8")

    game.undo()
    assert game.fen() == DEFAULT_POSITION
    assert game.turn() is Color.RED


def test_fen_semantic_validation_via_check_fen() -> None:
    assert validate_fen_string(DEFAULT_POSITION) is True
    assert CoTuLenh.check_fen(DEFAULT_POSITION).valid is True

    # Missing commanders
    missing = CoTuLenh.check_fen("11/11/11/11/11/11/11/11/11/11/11/11 r - - 0 1")
    assert not missing.valid
    assert any("Expected 1 red commander" in e.message for e in missing.errors)

    # Duplicate commanders
    dup = CoTuLenh.check_fen("6C4/11/11/11/11/11/11/11/11/11/11/6CC3 r - - 0 1")
    assert not dup.valid
    assert any(e.code is ErrorCode.COMMANDER_LIMIT_EXCEEDED for e in dup.errors)

    # Navy on pure land
    navy_land = CoTuLenh.check_fen("6c4/11/11/11/11/11/11/11/11/6n4/11/6C4 r - - 0 1")
    assert not navy_land.valid
    assert any(e.code is ErrorCode.BOARD_INVALID_TERRAIN for e in navy_land.errors)

    # Land piece on pure water
    land_water = CoTuLenh.check_fen("I10/11/11/11/11/11/11/11/11/11/11/6Cc3 r - - 0 1")
    assert not land_water.valid
    assert any(e.code is ErrorCode.BOARD_INVALID_TERRAIN for e in land_water.errors)

    # Invalid stack combination
    bad_stack = CoTuLenh.check_fen("6c4/11/11/11/11/11/11/11/11/(na)10/11/6C4 r - - 0 1")
    assert not bad_stack.valid
    assert any(e.code is ErrorCode.COMBINATION_FAILED for e in bad_stack.errors)

    # Valid stacks
    for valid_fen in (
        "6c4/11/11/11/11/11/11/11/11/(nft)10/11/6C4 r - - 0 1",
        "6c4/11/11/11/11/11/11/11/11/11/11/6C(TI)3 r - - 0 1",
        "6c4/11/11/11/11/11/11/11/11/11/11/6C(EA)3 r - - 0 1",
        "6c4/11/11/11/11/11/11/11/11/11/11/6C(FTI)3 r - - 0 1",
        "2c8/5h1h3/4s2(FTM)3/11/2iag6/3n7/5A5/11/11/8S2/5H1H3/10C r - - 0 1",
    ):
        assert CoTuLenh.check_fen(valid_fen).valid is True


def test_put_get_remove_partial_and_commander_tracking() -> None:
    game = CoTuLenh()
    game.clear()

    game.put(make_piece(PieceType.TANK, Color.RED), "e4")
    game.put(make_piece(PieceType.INFANTRY, Color.RED), "e4", allow_combine=True)
    stack = game.get("e4")
    assert stack is not None and stack.type is PieceType.TANK and len(stack.carrying) == 1
    assert game.get("e4", PieceType.INFANTRY) == Piece(Color.RED, PieceType.INFANTRY)

    removed_inf = game.remove("e4", make_piece(PieceType.INFANTRY, Color.RED))
    assert removed_inf is not None and removed_inf.type is PieceType.INFANTRY
    rem = game.get("e4")
    assert rem is not None and rem.type is PieceType.TANK and not rem.carrying

    # Removing non-existent piece raises ValueError
    with pytest.raises(ValueError, match="not found"):
        game.remove("e4", make_piece(PieceType.INFANTRY, Color.RED))

    # Commander limit enforcement and removal reset
    game.put(make_piece(PieceType.COMMANDER, Color.RED), "f1")
    with pytest.raises(CotulenhError) as exc_info:
        game.put(make_piece(PieceType.COMMANDER, Color.RED), "g1")
    assert exc_info.value.code is ErrorCode.COMMANDER_LIMIT_EXCEEDED

    game.remove("f1", make_piece(PieceType.COMMANDER, Color.RED))
    assert game.put(make_piece(PieceType.COMMANDER, Color.RED), "g1") is True


def test_commander_flying_general_and_hidden_in_stack() -> None:
    # Exposed horizontal move blocked
    game = CoTuLenh()
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.RED), "d1")
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "e12")
    dests = {m.to for m in game.moves(verbose=True, square="d1") if isinstance(m.to, str)}
    assert "d2" in dests
    assert "e1" not in dests

    # Staying in exposed file blocked, side step allowed
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.RED), "e1")
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "e12")
    dests2 = {m.to for m in game.moves(verbose=True, square="e1") if isinstance(m.to, str)}
    assert "d1" in dests2
    assert "e2" not in dests2

    # Blocker allows crossing
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.RED), "d1")
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "e12")
    game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "e7")
    dests3 = {m.to for m in game.moves(verbose=True, square="d1") if isinstance(m.to, str)}
    assert "e1" in dests3

    # Commander carried inside Tank can cross exposed file
    game.clear()
    game.put(
        make_piece(
            PieceType.TANK, Color.RED, carrying=[make_piece(PieceType.COMMANDER, Color.RED)]
        ),
        "d1",
    )
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "e12")
    dests4 = {m.to for m in game.moves(verbose=True, square="d1") if isinstance(m.to, str)}
    assert "e1" in dests4


def test_get_attackers_and_commander_attacked() -> None:
    game = CoTuLenh()
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "e5")
    assert game.get_attackers(SQUARE_MAP["e5"], Color.RED) == []

    # Blocked tank cannot attack, artillery shoots over blocker
    game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "e6")
    game.put(make_piece(PieceType.TANK, Color.RED), "e7")
    assert game.get_attackers(SQUARE_MAP["e5"], Color.RED) == []

    game.put(make_piece(PieceType.ARTILLERY, Color.RED), "e8")
    attackers = game.get_attackers(SQUARE_MAP["e5"], Color.RED)
    assert any(a.square == SQUARE_MAP["e8"] and a.type is PieceType.ARTILLERY for a in attackers)

    # Navy range 4 on land piece -> False; range 3 -> True; range 4 on navy -> True
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "g12")
    game.put(make_piece(PieceType.NAVY, Color.RED), "c12")
    assert not any(
        a.type is PieceType.NAVY for a in game.get_attackers(SQUARE_MAP["g12"], Color.RED)
    )

    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "f12")
    game.put(make_piece(PieceType.NAVY, Color.RED), "c12")
    assert any(a.type is PieceType.NAVY for a in game.get_attackers(SQUARE_MAP["f12"], Color.RED))

    game.clear()
    game.put(make_piece(PieceType.NAVY, Color.BLUE), "b10")
    game.put(make_piece(PieceType.NAVY, Color.RED), "b6")
    assert any(a.type is PieceType.NAVY for a in game.get_attackers(SQUARE_MAP["b10"], Color.RED))


def test_check_checkmate_stalemate_and_draws() -> None:
    # Known stalemate FEN from upstream checkmate.test.ts
    stalemate_game = CoTuLenh("11/11/11/11/11/11/11/11/3C7/4+M6/2c8/11 b - - 7 4")
    assert not stalemate_game.is_check()
    assert stalemate_game.is_stalemate()
    assert not stalemate_game.is_checkmate()
    assert stalemate_game.is_draw()
    assert stalemate_game.is_game_over()

    # Check vs exposure distinction
    game = CoTuLenh()
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.RED), "f1")
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "f12")
    assert not game.is_check()
    assert game.is_commander_in_danger(Color.RED)

    # Checkmate when surrounded and attackers protected
    mate = CoTuLenh()
    mate.clear()
    mate.put(make_piece(PieceType.COMMANDER, Color.RED), "k1")
    mate.put(make_piece(PieceType.TANK, Color.BLUE), "j2")
    mate.put(make_piece(PieceType.TANK, Color.BLUE), "k2")
    mate.put(make_piece(PieceType.TANK, Color.BLUE), "j1")
    mate.put(make_piece(PieceType.COMMANDER, Color.BLUE), "c12")
    assert mate.is_check()
    assert mate.is_checkmate()
    assert mate.is_game_over()

    # Fifty-move draw
    fifty = CoTuLenh("6c4/11/11/11/11/11/11/11/11/11/11/6C4 r - - 100 51")
    assert fifty.is_draw_by_fifty_moves()
    assert fifty.is_draw()
    assert fifty.is_game_over()

    # Threefold repetition tracks board placement + turn (ignoring half_moves and move_number)
    rep = setup_game_basic()
    rep.move(MoveInput(from_square="k1", to_square="k2"))
    rep.move(MoveInput(from_square="k12", to_square="k11"))
    assert len(rep.history()) == 2
    current_fen = rep.fen()
    assert not rep.is_threefold_repetition()
    rep.increment_position_count(current_fen)
    assert not rep.is_threefold_repetition()
    rep.increment_position_count(current_fen)
    assert rep.is_threefold_repetition()
    assert rep.is_draw()
    rep.decrement_position_count(current_fen)
    assert not rep.is_threefold_repetition()


def test_san_parsing_capture_stay_capture_and_disambiguation() -> None:
    game = setup_game_basic()
    game.put(make_piece(PieceType.ARTILLERY, Color.RED), "d2")
    game.put(make_piece(PieceType.ARTILLERY, Color.RED), "d4")
    game.put(make_piece(PieceType.NAVY, Color.BLUE), "b2")
    game.load(game.fen())

    moves = game.moves()
    assert "A2_b2" in moves
    assert "A4_b2" in moves

    res = game.move("A2_b2")
    assert res is not None
    assert res.san == "A2_b2"
    assert res.is_stay_capture
    assert game.get("d2") is not None and game.get("b2") is None

    # Regular SAN move on default position
    default_game = CoTuLenh()
    d5_moves = default_game.moves(square="d5", verbose=True)
    m = find_move(d5_moves, "d5", "d6")
    assert m is not None and m.san == "Ed6"

    with pytest.raises(ValueError, match="Invalid or illegal move"):
        game.move("InvalidMove")
