from __future__ import annotations

from cotulenh.game import CoTuLenh
from cotulenh.move_session import MoveSession
from cotulenh.types import (
    SQUARE_MAP,
    Color,
    GameOptions,
    PieceType,
)
from tests.helpers import find_verbose_move, make_piece, setup_game_basic


def test_heroic_promotion_on_check_and_undo_including_stack() -> None:
    # Tank moves to check Blue Commander -> becomes heroic; undo restores non-heroic
    game = CoTuLenh("6c4/11/11/11/11/11/11/11/11/4T6/2I8/5C5 r - - 0 1")
    game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "c7")
    game.load(game.fen())
    game.remove("e3")
    game.put(make_piece(PieceType.TANK, Color.RED), "e11")

    res = game.move({"from": "e11", "to": "e12", "piece": PieceType.TANK})
    assert res is not None
    assert game.get_heroic_status("e12") is True
    assert game.is_check() is True

    game.undo()
    assert game.get_heroic_status("e11") is False
    assert game.get("e12") is None
    assert game.is_check() is False

    # Nested stack: Blue Navy(AirForce) moves b2->c1 checking Red Commander f1 -> both heroic!
    stack_game = CoTuLenh()
    stack_game.clear()
    stack_game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "g12")
    stack_game.put(make_piece(PieceType.COMMANDER, Color.RED), "f1")
    stack_game.put(make_piece(PieceType.INFANTRY, Color.RED), "c6")
    stack_game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "c7")
    stack_game.put(
        make_piece(
            PieceType.NAVY, Color.BLUE, carrying=[make_piece(PieceType.AIR_FORCE, Color.BLUE)]
        ),
        "b2",
    )
    stack_game.load(stack_game.fen().replace(" r ", " b "))

    res2 = stack_game.move(
        {"from": "b2", "to": "c1", "piece": PieceType.NAVY, "deploy": False}
    )
    assert res2 is not None
    assert stack_game.get_heroic_status("c1") is True
    assert stack_game.get_heroic_status("c1", PieceType.AIR_FORCE) is True
    assert stack_game.is_check() is True

    stack_game.undo()
    assert stack_game.get_heroic_status("b2") is False
    assert stack_game.get_heroic_status("b2", PieceType.AIR_FORCE) is False
    assert stack_game.get("c1") is None


def test_last_guard_promotion_and_skip_option() -> None:
    def _build(skip: bool) -> CoTuLenh:
        g = CoTuLenh(options=GameOptions(skip_last_guard_promotion=skip))
        g.clear()
        g.put(make_piece(PieceType.COMMANDER, Color.RED), "e1")
        g.put(make_piece(PieceType.INFANTRY, Color.RED), "d2")
        g.put(make_piece(PieceType.INFANTRY, Color.RED), "f2")
        g.put(make_piece(PieceType.COMMANDER, Color.BLUE), "g12")
        g.put(make_piece(PieceType.TANK, Color.BLUE), "d3")
        g.load(g.fen().replace(" r ", " b "))
        return g

    promoted = _build(skip=False)
    promoted.move({"from": "d3", "to": "d2", "piece": PieceType.TANK})
    assert promoted.get_heroic_status("f2") is True

    skipped = _build(skip=True)
    skipped.move({"from": "d3", "to": "d2", "piece": PieceType.TANK})
    assert skipped.get_heroic_status("f2") is False

    # Carried pieces count toward total pieces -> no promotion
    carried = CoTuLenh()
    carried.clear()
    carried.put(make_piece(PieceType.COMMANDER, Color.RED), "e1")
    carried.put(
        make_piece(PieceType.TANK, Color.RED, carrying=[make_piece(PieceType.INFANTRY, Color.RED)]),
        "d2",
    )
    carried.put(make_piece(PieceType.COMMANDER, Color.BLUE), "g12")
    carried.load(carried.fen().replace(" r ", " b "))
    carried.move({"from": "g12", "to": "g11", "piece": PieceType.COMMANDER})
    assert carried.get_heroic_status("d2") is False
    assert carried.get_heroic_status("d2", PieceType.INFANTRY) is False


def test_deploy_auto_commit_history_and_undo_fixes() -> None:
    game = CoTuLenh("5c5/11/11/11/11/11/11/11/5(FTM)5/11/11/4C6 r - - 0 1")
    fen_before = game.fen()

    # Step 1: deploy Tank -> session stays open
    r1 = game.move({"from": "f4", "to": "f5", "piece": PieceType.TANK, "deploy": True})
    assert r1 is not None and not r1.completed
    assert game.get_session() is not None
    assert game.turn() is Color.RED

    # Undo single deploy clears session cleanly
    game.undo()
    assert game.get_session() is None
    assert game.fen() == fen_before

    # Deploy all 3 pieces -> auto-commit as single history entry
    game.move({"from": "f4", "to": "f5", "piece": PieceType.TANK, "deploy": True})
    game.move({"from": "f4", "to": "f3", "piece": PieceType.AIR_FORCE, "deploy": True})
    r3 = game.move({"from": "f4", "to": "g4", "piece": PieceType.MILITIA, "deploy": True})
    assert r3 is not None and r3.completed
    assert game.get_session() is None
    assert game.turn() is Color.BLUE
    assert len(game.history()) == 1

    # Undo committed deploy restores full 3-piece stack
    game.undo()
    assert game.get_session() is None
    assert game.turn() is Color.RED
    restored = game.get("f4")
    assert restored is not None and restored.type is PieceType.AIR_FORCE
    assert len(restored.carrying) == 2

    # Empty deploy session edge case: undo clears it
    empty_session = MoveSession(
        game,
        stack_square=SQUARE_MAP["f4"],
        turn=Color.RED,
        original_piece=restored,
        is_deploy=True,
    )
    game.set_session(empty_session)
    game.undo()
    assert game.get_session() is None


def test_deploy_san_and_recombine_with_terrain_filtering() -> None:
    game = setup_game_basic()
    game.put(
        make_piece(PieceType.NAVY, Color.RED, carrying=[make_piece(PieceType.TANK, Color.RED)]),
        "c3",
    )

    # Deploy Navy c3->c5, then inspect recombine move T>&c5
    game.move({"from": "c3", "to": "c5", "piece": PieceType.NAVY, "deploy": True})
    moves = game.moves(square="c3", verbose=True)
    recomb = find_verbose_move(moves, "c3", "c5", piece=PieceType.TANK)
    assert recomb is not None
    assert recomb.san == "T>&c5"
    assert recomb.lan == "Tc3>&c5"

    # Execute recombine via SAN
    game.move("T>&c5")
    assert game.get_session() is None
    c5 = game.get("c5")
    assert c5 is not None and c5.type is PieceType.NAVY
    assert len(c5.carrying) == 1 and c5.carrying[0].type is PieceType.TANK

    # Terrain-invalid recombine filtered out: Tank deploys to pure land d3 -> Navy cannot recombine
    game2 = setup_game_basic()
    game2.put(
        make_piece(PieceType.NAVY, Color.RED, carrying=[make_piece(PieceType.TANK, Color.RED)]),
        "c3",
    )
    game2.move({"from": "c3", "to": "d3", "piece": PieceType.TANK, "deploy": True})
    moves2 = game2.moves(square="c3", verbose=True)
    assert find_verbose_move(moves2, "c3", "d3", piece=PieceType.NAVY) is None

    # Deploy SAN notation for partial deploy (Tank stays, Infantry deploys)
    game3 = setup_game_basic()
    game3.put(
        make_piece(PieceType.TANK, Color.RED, carrying=[make_piece(PieceType.INFANTRY, Color.RED)]),
        "c2",
    )
    game3.load(game3.fen())
    res = game3.move("I>c3")
    assert res is not None
    assert res.san == "T<I>c3"
    assert res.is_deploy
    assert game3.turn() is Color.RED
    assert game3.can_commit_session() is True
    commit = game3.commit_session()
    assert commit.success is True
    assert game3.turn() is Color.BLUE
