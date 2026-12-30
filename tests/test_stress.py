from __future__ import annotations

import random

from cotulenh import CoTuLenh


def _play_random_game(game: CoTuLenh, depth: int, rng: random.Random) -> list[str]:
    played: list[str] = []
    for _ in range(depth):
        if game.is_game_over():
            break
        legal_moves = game.moves()
        if not legal_moves:
            break
        captures = [m for m in legal_moves if "x" in m or "_" in m]
        chosen = rng.choice(captures) if captures else rng.choice(legal_moves)
        res = game.move(chosen)
        assert res is not None
        played.append(chosen)
    return played


def test_seeded_random_playouts_and_full_undo() -> None:
    rng = random.Random(42)
    for _ in range(5):
        game = CoTuLenh()
        initial_fen = game.fen()
        played = _play_random_game(game, depth=25, rng=rng)
        assert len(played) > 0
        assert game.fen()

        if game.get_session() is not None:
            game.cancel_session()

        committed_count = len(game.history())
        for _ in range(committed_count):
            game.undo()
        assert game.fen() == initial_fen
