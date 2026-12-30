from __future__ import annotations

import pytest

from cotulenh import (
    DEFAULT_POSITION,
    SIMPLIFIED_BOARD_FEN,
    SIMPLIFIED_POSITION,
    SQUARE_MAP,
    Color,
    CoTuLenh,
    CotulenhError,
    ErrorCode,
    MoveFlag,
    MoveInput,
    PieceSpecialRules,
    PieceType,
    algebraic,
)
from tests.helpers import find_verbose_move, make_piece


def test_threefold_repetition_ignores_half_moves_and_move_number() -> None:
    game = CoTuLenh("6c2ii/11/11/11/11/11/11/11/11/11/11/5C3II r - - 0 1")
    assert not game.is_threefold_repetition()

    # Cycle 1: return to starting placement + RED turn (half_moves=4, move_number=3)
    for src, dst in (("k1", "k2"), ("k12", "k11"), ("k2", "k1"), ("k11", "k12")):
        assert game.move(MoveInput(from_square=src, to_square=dst)) is not None
    assert game.half_moves() == 4
    assert game.move_number() == 3
    assert not game.is_threefold_repetition()

    # Cycle 2: 3rd occurrence of starting placement + RED turn (half_moves=8, move_number=5)
    for src, dst in (("k1", "k2"), ("k12", "k11"), ("k2", "k1"), ("k11", "k12")):
        assert game.move(MoveInput(from_square=src, to_square=dst)) is not None
    assert game.half_moves() == 8
    assert game.move_number() == 5
    assert game.is_threefold_repetition()
    assert game.is_draw()
    assert game.is_game_over()

    # Undo immediately clears repetition state
    game.undo()
    assert not game.is_threefold_repetition()
    assert not game.is_draw()

    # Same placement with opposite turn does not trigger threefold repetition
    same_board_other_turn = game.fen().replace(" b ", " r ")
    game.increment_position_count(same_board_other_turn)
    game.increment_position_count(same_board_other_turn)
    assert not game.is_threefold_repetition()


def test_pgn_result_on_commander_captured_both_sides() -> None:
    # Red Tank captures Blue Commander -> "1-0"
    red_win = CoTuLenh("6c4/11/6T4/11/11/11/11/11/11/11/11/5C5 r - - 0 1")
    red_win.move({"from": "g10", "to": "g12", "piece": PieceType.TANK})
    assert red_win.is_commander_captured()
    assert red_win.is_game_over()

    pgn_red = red_win.pgn()
    assert '[Result "1-0"]' in pgn_red
    assert pgn_red.endswith("1-0")

    reloaded_red = CoTuLenh()
    assert reloaded_red.load_pgn(pgn_red, strict=True) is True
    assert reloaded_red.get_headers()["Result"] == "1-0"

    wrong_draw_pgn = pgn_red.replace("1-0", "1/2-1/2")
    with pytest.raises(CotulenhError) as exc_info:
        CoTuLenh().load_pgn(wrong_draw_pgn, strict=True)
    assert exc_info.value.code is ErrorCode.FEN_INVALID_FORMAT

    fixed_red = CoTuLenh()
    assert fixed_red.load_pgn(wrong_draw_pgn, strict=False) is True
    assert fixed_red.get_headers()["Result"] == "1-0"

    # Blue Tank captures Red Commander -> "0-1"
    blue_win = CoTuLenh("6c4/11/11/11/11/11/11/11/11/5t5/11/5C5 b - - 0 1")
    blue_win.move({"from": "f3", "to": "f1", "piece": PieceType.TANK})
    assert blue_win.is_commander_captured()
    pgn_blue = blue_win.pgn()
    assert '[Result "0-1"]' in pgn_blue
    assert pgn_blue.endswith("0-1")

    reloaded_blue = CoTuLenh()
    assert reloaded_blue.load_pgn(pgn_blue, strict=True) is True
    assert reloaded_blue.get_headers()["Result"] == "0-1"

    # Position where Blue Commander is missing on Red's turn (not checkmate, only captured)
    missing_blue = CoTuLenh("11/11/11/11/11/11/11/11/11/11/11/6C4 r - - 0 1")
    assert missing_blue.is_commander_captured()
    assert not missing_blue.is_checkmate()
    assert '[Result "1-0"]' in missing_blue.pgn()


def test_fifty_move_clock_resets_on_capture_stay_capture_and_suicide_capture() -> None:
    # Normal capture resets half_moves
    cap_game = CoTuLenh("6c4/11/11/11/11/11/11/11/4i6/4T6/11/5C5 r - - 20 11")
    cap_game.move({"from": "e3", "to": "e4", "piece": PieceType.TANK})
    assert cap_game.half_moves() == 0
    cap_game.undo()
    assert cap_game.half_moves() == 20

    # Stay capture (Artillery firing at Navy on sea) resets half_moves
    stay_game = CoTuLenh("6c4/11/11/11/11/11/11/11/1n2A6/11/11/5C5 r - - 24 13")
    res_stay = stay_game.move(
        {"from": "e4", "to": "b4", "piece": PieceType.ARTILLERY, "stay": True}
    )
    assert res_stay is not None and res_stay.is_stay_capture
    assert stay_game.half_moves() == 0
    stay_game.undo()
    assert stay_game.half_moves() == 24

    # Suicide capture (Air Force attacking enemy Anti-Air in air defense zone) resets half_moves
    suicide_game = CoTuLenh("6c4/11/11/11/11/11/4g6/11/4F6/11/11/5C5 r - - 30 16")
    res_suicide = suicide_game.move({"from": "e4", "to": "e6", "piece": PieceType.AIR_FORCE})
    assert res_suicide is not None and res_suicide.is_suicide_capture
    assert suicide_game.half_moves() == 0
    suicide_game.undo()
    assert suicide_game.half_moves() == 30

    # Multi-step deploy: non-capturing increments half_moves; capturing second step resets it
    deploy_game = CoTuLenh("6c4/11/11/11/11/11/11/11/4(TI)6/11/11/5C5 r - - 18 10")
    deploy_game.move({"from": "e4", "to": "e5", "piece": PieceType.INFANTRY, "deploy": True})
    deploy_game.move({"from": "e4", "to": "d4", "piece": PieceType.TANK, "deploy": True})
    assert deploy_game.get_session() is None
    assert deploy_game.half_moves() == 19

    deploy_cap = CoTuLenh("6c4/11/11/11/11/11/11/11/3i(TI)6/11/11/5C5 r - - 18 10")
    deploy_cap.move({"from": "e4", "to": "e5", "piece": PieceType.INFANTRY, "deploy": True})
    deploy_cap.move({"from": "e4", "to": "d4", "piece": PieceType.TANK, "deploy": True})
    assert deploy_cap.get_session() is None
    assert deploy_cap.half_moves() == 0


def test_missile_get_attackers_respects_diagonal_range_and_blocking() -> None:
    # Regular Missile at g3 cannot attack or check diagonally at distance 2 (e5)
    game = CoTuLenh("11/11/11/11/11/11/11/4c6/11/6S4/11/5C5 b - - 0 1")
    assert game.get_attackers(SQUARE_MAP["e5"], Color.RED) == []
    assert not game.is_check()

    # Regular Missile at g3 DOES attack diagonally at distance 1 (f4) and orthogonally at 2 (g5)
    game_diag1 = CoTuLenh("11/11/11/11/11/11/11/11/5c5/6S4/11/5C5 b - - 0 1")
    diag1_attackers = game_diag1.get_attackers(SQUARE_MAP["f4"], Color.RED)
    assert any(a.type is PieceType.MISSILE for a in diag1_attackers)
    assert game_diag1.is_check()

    game_ortho2 = CoTuLenh("11/11/11/11/11/11/11/6c4/11/6S4/11/5C5 b - - 0 1")
    ortho2_attackers = game_ortho2.get_attackers(SQUARE_MAP["g5"], Color.RED)
    assert any(a.type is PieceType.MISSILE for a in ortho2_attackers)
    assert game_ortho2.is_check()

    # Heroic Missile at g3 attacks diagonally at distance 2 (e5), but NOT distance 3 (d6)
    hero_diag2 = CoTuLenh("11/11/11/11/11/11/11/4c6/11/6+S4/11/5C5 b - - 0 1")
    hero_diag2_attackers = hero_diag2.get_attackers(SQUARE_MAP["e5"], Color.RED)
    assert any(a.type is PieceType.MISSILE for a in hero_diag2_attackers)
    assert hero_diag2.is_check()

    hero_diag3 = CoTuLenh("11/11/11/11/11/11/3c7/11/11/6+S4/11/5C5 b - - 0 1")
    assert hero_diag3.get_attackers(SQUARE_MAP["d6"], Color.RED) == []
    assert not hero_diag3.is_check()


def test_missile_blocked_by_headquarter_and_tank_config_cleaned() -> None:
    assert not hasattr(PieceSpecialRules(), "tank_shoot_over_blocking")

    # Blue Headquarter at g4 blocks Red Missile at g3 from shooting Blue Tank at g5
    game = CoTuLenh("5c5/11/11/11/11/11/11/6t4/6h4/6S4/11/4C6 r - - 0 1")
    moves = game.moves(square="g3", verbose=True)
    dests = {m.to for m in moves if isinstance(m.to, str)}
    assert "g4" in dests  # Can capture the HQ directly
    assert "g5" not in dests  # Blocked by HQ from shooting g5
    assert game.get_attackers(SQUARE_MAP["g5"], Color.RED) == []

    # Friendly HQ at g4 also blocks Red Missile at g3 from shooting Blue Commander at g5
    friendly_hq = CoTuLenh("11/11/11/11/11/11/11/6c4/6H4/6S4/11/4C6 r - - 0 1")
    assert "g5" not in {
        m.to for m in friendly_hq.moves(square="g3", verbose=True) if isinstance(m.to, str)
    }
    assert friendly_hq.get_attackers(SQUARE_MAP["g5"], Color.RED) == []

    # Heroic Missile at g3 is also blocked diagonally by HQ at f4 from shooting e5
    hero_blocked = CoTuLenh("5c5/11/11/11/11/11/11/4t6/5h5/6+S4/11/4C6 r - - 0 1")
    hero_dests = {
        m.to for m in hero_blocked.moves(square="g3", verbose=True) if isinstance(m.to, str)
    }
    assert "f4" in hero_dests
    assert "e5" not in hero_dests


def test_air_force_capturing_enemy_air_force_forces_occupy() -> None:
    # Red Air Force at e4 vs Blue Air Force at e7 and Blue Infantry at h4
    game = CoTuLenh("5c5/11/11/11/11/4f6/11/11/4F2i3/11/11/4C6 r - - 0 1")
    af_moves = game.moves(square="e4", verbose=True)

    # Capturing enemy Air Force at e7 MUST be normal CAPTURE only (no STAY_CAPTURE)
    e7_moves = [m for m in af_moves if m.to == "e7"]
    assert len(e7_moves) == 1
    assert e7_moves[0].is_capture
    assert not e7_moves[0].is_stay_capture

    # Capturing non-Air-Force land piece at h4 still offers both CAPTURE and STAY_CAPTURE
    h4_moves = [m for m in af_moves if m.to == "h4"]
    assert len(h4_moves) == 2
    assert any(m.is_capture and not m.is_stay_capture for m in h4_moves)
    assert any(m.is_stay_capture and not m.is_capture for m in h4_moves)

    # Capturing an enemy stack led by Air Force (ft) also forces CAPTURE only
    stack_game = CoTuLenh("5c5/11/11/11/11/4(ft)6/11/11/4F6/11/11/4C6 r - - 0 1")
    stack_e7 = [m for m in stack_game.moves(square="e4", verbose=True) if m.to == "e7"]
    assert len(stack_e7) == 1
    assert stack_e7[0].is_capture and not stack_e7[0].is_stay_capture


def test_navy_blocked_by_land_pieces_on_coast_and_river_mouth() -> None:
    # Friendly Infantry at c3 blocks Red Navy at c2 from passing to c4/c5/c6
    coast_friendly = CoTuLenh("6c4/11/11/11/11/11/11/11/11/2I8/2N8/5C5 r - - 0 1")
    c2_dests = {
        m.to for m in coast_friendly.moves(square="c2", verbose=True) if isinstance(m.to, str)
    }
    assert "c3" in c2_dests  # Can combine with Infantry at c3
    assert "c4" not in c2_dests
    assert "c5" not in c2_dests
    assert "c6" not in c2_dests

    # Enemy Infantry at c3 blocks Red Navy at c2 from moving to empty c4/c5
    coast_enemy = CoTuLenh("6c4/11/11/11/11/11/11/11/11/2i8/2N8/5C5 r - - 0 1")
    c2_enemy_dests = {
        m.to for m in coast_enemy.moves(square="c2", verbose=True) if isinstance(m.to, str)
    }
    assert "c3" in c2_enemy_dests
    assert "c4" not in c2_enemy_dests
    assert "c5" not in c2_enemy_dests

    # Land piece at d6 blocks Red Navy at c6 from passing through to e6
    river_blocked = CoTuLenh("6c4/11/11/11/11/11/2NI7/11/11/11/11/5C5 r - - 0 1")
    c6_dests = {
        m.to for m in river_blocked.moves(square="c6", verbose=True) if isinstance(m.to, str)
    }
    assert "e6" not in c6_dests

    # Naval gun can still shoot over land blocker into deep land (stay capture)
    gun_over_blocker = CoTuLenh("6c4/11/11/11/11/11/11/11/1NI1t6/11/11/5C5 r - - 0 1")
    b4_moves = gun_over_blocker.moves(square="b4", verbose=True)
    e4_move = find_verbose_move(b4_moves, "b4", "e4")
    assert e4_move is not None and e4_move.is_stay_capture


def test_commander_carried_inside_carrier_exempt_from_flying_general() -> None:
    # Red Tank carrying Commander at d1 can move as combined stack onto exposed file e1
    tank_game = CoTuLenh("4c6/11/11/11/11/11/11/11/11/11/11/3(TC)7 r - - 0 1")
    combined_move = tank_game.move(
        {"from": "d1", "to": "e1", "piece": PieceType.TANK, "deploy": False}
    )
    assert combined_move is not None
    assert not combined_move.is_deploy
    assert not tank_game.is_commander_in_danger(Color.RED)

    # Deploying Commander alone out of Tank onto exposed file e1 is still forbidden
    tank_deploy = CoTuLenh("4c6/11/11/11/11/11/11/11/11/11/11/3(TC)7 r - - 0 1")
    deploy_moves = tank_deploy.moves(square="d1", verbose=True)
    assert (
        find_verbose_move(deploy_moves, "d1", "e1", piece=PieceType.COMMANDER, is_deploy=True)
        is None
    )

    # Deploying Tank away from (TC) on exposed file e1 cannot commit if Commander stays exposed
    tank_leave = CoTuLenh("4c6/11/11/11/11/11/11/11/11/11/11/4(TC)6 r - - 0 1")
    tank_leave.move({"from": "e1", "to": "d1", "piece": PieceType.TANK, "deploy": True})
    assert not tank_leave.can_commit_session()

    # Air Force carrying Commander can also cross exposed file
    af_game = CoTuLenh("4c6/11/11/11/11/11/11/11/11/11/11/3(FC)7 r - - 0 1")
    res_af = af_game.move({"from": "d1", "to": "e1", "piece": PieceType.AIR_FORCE, "deploy": False})
    assert res_af is not None and not res_af.is_deploy

    # Navy carrying Commander on coast c1 can face Blue Commander at c12
    navy_game = CoTuLenh("2c8/11/11/11/11/11/11/11/11/11/11/1(NC)9 r - - 0 1")
    res_navy = navy_game.move({"from": "b1", "to": "c1", "piece": PieceType.NAVY, "deploy": False})
    assert res_navy is not None and not res_navy.is_deploy

    # Standalone Red Commander CAN move onto file e when Blue Commander is inside HQ or Tank
    for enemy_carrier in ("(hc)", "(tc)"):
        shielded = CoTuLenh(f"4{enemy_carrier}6/11/11/11/11/11/11/11/11/11/11/3C7 r - - 0 1")
        res = shielded.move({"from": "d1", "to": "e1", "piece": PieceType.COMMANDER})
        assert res is not None
        assert not shielded.is_commander_in_danger(Color.RED)


def test_set_heroic_status_refreshes_air_defense_immediately() -> None:
    game = CoTuLenh("6c4/11/11/11/11/11/4g6/11/11/11/4F6/5C5 r - - 0 1")
    # Regular Blue Anti-Air at e6 (level 1) does NOT cover e4 (distance 2)
    assert "e4" not in game.get_air_defense_influence()[Color.BLUE]
    assert find_verbose_move(game.moves(square="e2", verbose=True), "e2", "e4") is not None

    # Promoting Anti-Air via set_heroic_status immediately expands air defense to level 2
    assert game.set_heroic_status("e6", PieceType.ANTI_AIR, True) is True
    assert "e6" in game.get_air_defense_influence()[Color.BLUE].get("e4", [])
    assert find_verbose_move(game.moves(square="e2", verbose=True), "e2", "e4") is None

    # Demoting immediately shrinks air defense back to level 1
    assert game.set_heroic_status("e6", PieceType.ANTI_AIR, False) is True
    assert "e4" not in game.get_air_defense_influence()[Color.BLUE]
    assert find_verbose_move(game.moves(square="e2", verbose=True), "e2", "e4") is not None

    # Automatic promotion on check (across bridge f7->f6) updates air defense immediately
    promo_game = CoTuLenh()
    promo_game.clear()
    promo_game.put(make_piece(PieceType.COMMANDER, Color.RED), "f5")
    promo_game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "k12")
    promo_game.put(make_piece(PieceType.ANTI_AIR, Color.BLUE), "f7")
    promo_game.put(make_piece(PieceType.INFANTRY, Color.RED), "k1")
    promo_game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "c12")
    promo_game.load(promo_game.fen().replace(" r ", " b "))

    promo_game.move({"from": "f7", "to": "f6", "piece": PieceType.ANTI_AIR})
    assert promo_game.get_heroic_status("f6") is True
    # Heroic Anti-Air at f6 now protects f4 (distance 2)
    assert "f6" in promo_game.get_air_defense_influence()[Color.BLUE].get("f4", [])
    promo_game.undo()
    assert promo_game.get_heroic_status("f7") is False
    assert "f5" not in promo_game.get_air_defense_influence()[Color.BLUE]


def test_simplified_17_piece_preset() -> None:
    assert SIMPLIFIED_POSITION == f"{SIMPLIFIED_BOARD_FEN} r - - 0 1"
    assert CoTuLenh.check_fen(SIMPLIFIED_POSITION).valid is True

    simplified = CoTuLenh(SIMPLIFIED_POSITION)
    standard = CoTuLenh(DEFAULT_POSITION)
    assert simplified.fen() == SIMPLIFIED_POSITION

    red_pieces = []
    blue_pieces = []
    for sq_idx in SQUARE_MAP.values():
        sq = algebraic(sq_idx)
        s_piece = simplified.get(sq)
        d_piece = standard.get(sq)
        if sq in ("d5", "j5", "d8", "j8"):
            assert d_piece is not None and d_piece.type is PieceType.ENGINEER
            assert s_piece is None
        else:
            assert s_piece == d_piece
        if s_piece is not None:
            assert s_piece.type is not PieceType.ENGINEER
            if s_piece.color is Color.RED:
                red_pieces.append(s_piece)
            else:
                blue_pieces.append(s_piece)

    assert len(red_pieces) == 17
    assert len(blue_pieces) == 17
    assert len(simplified.legal_moves()) > 0
    assert MoveFlag.NORMAL in MoveFlag
