"""Differential testing harness comparing Node.js @cotulenh/core vs Python cotulenh."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

from cotulenh import (
    DEFAULT_POSITION,
    CoTuLenh,
    GameOptions,
    MoveResult,
    Piece,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
ORACLE_SCRIPT = REPO_ROOT / "scripts" / "ts_oracle.mjs"

TACTICAL_FENS: tuple[tuple[str, str], ...] = (
    ("initial_position", DEFAULT_POSITION),
    ("stalemate_heroic_militia", "11/11/11/11/11/11/11/11/3C7/4+M6/2c8/11 b - - 7 4"),
    ("heroic_tank_check", "5c5/11/11/11/11/11/11/11/4+T6/11/11/4C6 r - - 0 1"),
    ("tank_infantry_combine", "5c5/11/11/11/11/11/4I6/4T6/11/11/11/4C6 r - - 0 1"),
    ("heroic_tank_combine", "5c5/11/11/11/11/11/4I6/4+T6/11/11/11/4C6 r - - 0 1"),
    ("complex_stacks_fen", "2c8/5h1h3/4s2(FTM)3/11/2iag6/3n7/5A5/11/11/8S2/5H1H3/10C r - - 0 1"),
    ("navy_stack_coastal", "5c5/11/11/11/11/11/11/11/11/2(NFT)8/11/6C4 r - - 0 1"),
    ("navy_stack_pure_water", "5c5/11/11/11/11/11/11/11/11/(NFT)10/11/6C4 r - - 0 1"),
    ("air_force_vs_air_defense", "5c5/11/11/11/11/2g8/2g8/11/2F8/11/11/6C4 r - - 0 1"),
    ("heroic_air_force_vs_ad", "5c5/11/11/11/11/2g8/2g8/11/2+F8/11/11/6C4 r - - 0 1"),
    ("heavy_river_and_bridges", "5c5/11/11/11/11/11/11/4AA1A3/11/11/11/6C4 r - - 0 1"),
    ("navy_diagonal_corners", "5c5/11/11/11/2n8/3N7/2N8/2n8/11/11/11/6C4 r - - 0 1"),
    ("stay_capture_artillery_navy", "5c5/11/11/11/11/11/11/11/3A7/11/1n1A7/6C4 r - - 0 1"),
    ("flying_general_exposed", "6c4/11/11/11/11/11/11/11/11/11/11/6C4 r - - 0 1"),
    ("flying_general_blocked", "5c5/11/11/11/11/5i5/11/11/11/11/11/4C6 r - - 0 1"),
    ("commander_in_tank_stack", "5c5/11/11/11/11/11/11/11/11/11/11/3(TC)7 r - - 0 1"),
    ("last_guard_trigger", "6c4/11/11/11/11/11/11/11/11/3t7/3I1I5/4C6 b - - 0 1"),
    ("checkmate_corner", "2c8/11/11/11/11/11/11/11/11/11/9tt/9tC r - - 0 1"),
    ("fifty_move_draw", "5c5/11/11/11/11/11/11/11/11/11/11/6C4 r - - 100 51"),
    ("deploy_ftm_stack", "5c5/11/11/11/11/11/11/11/5(FTM)5/11/11/4C6 r - - 0 1"),
    ("deploy_tm_stack", "6c4/11/11/11/11/6m4/11/11/5(TM)5/11/11/5C5 r - - 0 1"),
    ("engineer_heavy_stack", "5c5/11/11/11/11/11/11/11/11/11/11/6C(EA)3 r - - 0 1"),
    ("hq_commander_stack", "5c5/11/11/11/11/11/11/11/11/11/11/6(HC)4 r - - 0 1"),
    ("missile_diagonal_heroic", "5c5/11/11/11/11/11/6s4/11/11/6+S4/11/6C4 r - - 0 1"),
    ("navy_torpedo_and_gun", "5c5/11/11/11/2n8/11/11/11/2N2i1t3/11/11/6C4 r - - 0 1"),
)

PERFT_CASES: tuple[tuple[str, str, int], ...] = (
    ("initial_d1", DEFAULT_POSITION, 1),
    ("stalemate_d1", "11/11/11/11/11/11/11/11/3C7/4+M6/2c8/11 b - - 7 4", 1),
    ("tactical_d2_bridges", "5c5/11/11/11/11/11/11/4AA1A3/11/11/11/6C4 r - - 0 1", 2),
    ("tactical_d2_ad", "5c5/11/11/11/11/2g8/2g8/11/2F8/11/11/6C4 r - - 0 1", 2),
    ("tactical_d2_navy", "5c5/11/11/11/2n8/11/11/11/2N2i1t3/11/11/6C4 r - - 0 1", 2),
    ("tactical_d2_stack", "6c4/11/11/11/11/6m4/11/11/5(TM)5/11/11/5C5 r - - 0 1", 2),
)


def _serialize_piece(piece: Piece | None) -> dict[str, Any] | None:
    if piece is None:
        return None
    return {
        "color": piece.color.value,
        "type": piece.type.value,
        "heroic": bool(piece.heroic),
        "carrying": [_serialize_piece(c) for c in piece.carrying],
    }


def _serialize_move_result(m: MoveResult) -> dict[str, Any]:
    if isinstance(m.to, dict):
        to_val: Any = {k: _serialize_piece(v) for k, v in sorted(m.to.items())}
    else:
        to_val = m.to
    return {
        "color": m.color.value,
        "from": m.from_square,
        "to": to_val,
        "piece": _serialize_piece(m.piece),
        "flags": m.flags,
        "san": m.san,
        "lan": m.lan,
        "completed": bool(m.completed),
        "captured": [_serialize_piece(c) for c in (m.captured or [])],
    }


def _serialize_air_defense(game: CoTuLenh) -> dict[str, dict[str, list[str]]]:
    influence = game.get_air_defense_influence()
    out: dict[str, dict[str, list[str]]] = {}
    for color_enum in influence:
        side = influence[color_enum]
        out[color_enum.value] = {sq: sorted(defs) for sq, defs in sorted(side.items())}
    return out


def _serialize_board(game: CoTuLenh) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for row in game.board():
        for cell in row:
            if cell is not None:
                out[cell.square] = _serialize_piece(game.get(cell.square))
    return dict(sorted(out.items()))


def _serialize_deploy_state(game: CoTuLenh) -> dict[str, Any] | None:
    view = game.get_deploy_state()
    if view is None:
        return None
    return {
        "stack_square": view.stack_square,
        "turn": view.turn.value,
        "original_piece": _serialize_piece(view.original_piece),
        "moved_pieces": [_serialize_piece(p) for p in view.moved_pieces],
        "remaining_pieces": [_serialize_piece(p) for p in view.remaining_pieces],
        "stay_piece": _serialize_piece(view.stay_piece),
        "can_commit": bool(view.can_commit),
        "is_complete": bool(view.is_complete),
    }


def py_snapshot(game: CoTuLenh) -> dict[str, Any]:
    verbose_moves = game.moves(verbose=True)
    legal_moves = sorted(
        (_serialize_move_result(m) for m in verbose_moves),
        key=lambda a: (
            f"{a['from']}|{json.dumps(a['to'], sort_keys=True)}|"
            f"{a['piece']['type']}|{a['flags']}|{a['san']}|{a['lan']}"
        ),
    )
    return {
        "fen": game.fen(),
        "turn": game.turn().value,
        "half_moves": game.half_moves(),
        "move_number": game.move_number(),
        "status": {
            "is_check": game.is_check(),
            "is_checkmate": game.is_checkmate(),
            "is_stalemate": game.is_stalemate(),
            "is_draw": game.is_draw(),
            "is_draw_by_fifty_moves": game.is_draw_by_fifty_moves(),
            "is_threefold_repetition": game.is_threefold_repetition(),
            "is_commander_captured": game.is_commander_captured(),
            "is_game_over": game.is_game_over(),
        },
        "board": _serialize_board(game),
        "air_defense": _serialize_air_defense(game),
        "deploy_state": _serialize_deploy_state(game),
        "legal_moves": legal_moves,
    }


def py_perft(game: CoTuLenh, depth: int) -> int:
    if depth == 0:
        return 1
    moves = game.moves(verbose=True)
    if depth == 1:
        return len(moves)
    total = 0
    for m in moves:
        assert isinstance(m.to, str)
        res = game.move(
            {
                "from": m.from_square,
                "to": m.to,
                "piece": m.piece.type,
                "stay": m.is_stay_capture,
                "deploy": m.is_deploy,
            }
        )
        if res is not None and not res.completed:
            game.cancel_session()
            total += 1
            continue
        total += py_perft(game, depth - 1)
        game.undo()
    return total


class TsOracle:
    def __init__(self) -> None:
        self._proc = subprocess.Popen(
            ["node", str(ORACLE_SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(REPO_ROOT),
        )

    def call(self, payload: dict[str, Any]) -> Any:
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            stderr = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"TS oracle exited unexpectedly: {stderr}")
        resp = json.loads(line)
        if not resp.get("ok"):
            raise RuntimeError(f"TS oracle error: {resp.get('error')}")
        return resp["data"]

    def close(self) -> None:
        if self._proc.stdin:
            self._proc.stdin.close()
        self._proc.wait(timeout=5)


def assert_equal_snapshot(
    label: str,
    ts_snap: dict[str, Any],
    py_snap: dict[str, Any],
    context: dict[str, Any],
) -> None:
    if ts_snap == py_snap:
        return

    for key in (
        "fen",
        "turn",
        "half_moves",
        "move_number",
        "status",
        "board",
        "air_defense",
        "deploy_state",
        "legal_moves",
    ):
        if ts_snap[key] != py_snap[key]:
            print(f"\n[MISMATCH] {label} | field={key}", file=sys.stderr)
            print(f"Context: {json.dumps(context)}", file=sys.stderr)
            if key == "legal_moves":
                ts_set = {json.dumps(m, sort_keys=True) for m in ts_snap[key]}
                py_set = {json.dumps(m, sort_keys=True) for m in py_snap[key]}
                print(
                    f"TS count={len(ts_snap[key])}, PY count={len(py_snap[key])}",
                    file=sys.stderr,
                )
                print(f"Only in TS: {sorted(ts_set - py_set)[:5]}", file=sys.stderr)
                print(f"Only in PY: {sorted(py_set - ts_set)[:5]}", file=sys.stderr)
            else:
                print(f"TS: {json.dumps(ts_snap[key], sort_keys=True)}", file=sys.stderr)
                print(f"PY: {json.dumps(py_snap[key], sort_keys=True)}", file=sys.stderr)
            raise AssertionError(f"Differential mismatch on {label} ({key})")


def _pick_weighted_move(rng: random.Random, moves: list[dict[str, Any]]) -> dict[str, Any]:
    interesting = [
        m
        for m in moves
        if any(flag in m["flags"] for flag in ("c", "s", "k", "d", "b"))
    ]
    if interesting and rng.random() < 0.7:
        return rng.choice(interesting)
    return rng.choice(moves)


def run_differential_suite(games: int, max_ply: int, seed: int) -> dict[str, int]:
    oracle = TsOracle()
    stats = {
        "corpus_positions": 0,
        "fuzz_games": 0,
        "total_moves_compared": 0,
        "error_parity_checks": 0,
        "undo_checks": 0,
        "deploy_session_steps": 0,
        "perft_cases": 0,
        "perft_nodes": 0,
        "pgn_roundtrips": 0,
    }

    try:
        # 1. Fixed tactical corpus
        for name, fen in TACTICAL_FENS:
            ts_snap = oracle.call({"cmd": "reset", "fen": fen})
            py_game = CoTuLenh(fen)
            assert_equal_snapshot(f"corpus:{name}", ts_snap, py_snapshot(py_game), {"fen": fen})
            stats["corpus_positions"] += 1

        # 2. Deploy, recombine, undo, cancel, commit scenarios
        def _mv(frm: str, to: str, piece: str) -> dict[str, Any]:
            return {
                "cmd": "move",
                "move": {"from": frm, "to": to, "piece": piece, "deploy": True},
            }

        deploy_scenarios: list[tuple[str, str, list[dict[str, Any]]]] = [
            (
                "ftm_full_deploy_and_undo",
                "5c5/11/11/11/11/11/11/11/5(FTM)5/11/11/4C6 r - - 0 1",
                [
                    _mv("f4", "f5", "t"),
                    _mv("f4", "f3", "f"),
                    {"cmd": "undo"},
                    _mv("f4", "f3", "f"),
                    _mv("f4", "g4", "m"),
                    {"cmd": "undo"},
                ],
            ),
            (
                "nft_recombine_and_commit",
                "5c5/11/11/11/11/11/11/11/11/2(NFT)8/11/6C4 r - - 0 1",
                [
                    _mv("c3", "c5", "n"),
                    _mv("c3", "c5", "t"),
                    {"cmd": "commit"},
                    {"cmd": "undo"},
                ],
            ),
            (
                "tm_partial_commit_and_cancel",
                "6c4/11/11/11/11/6m4/11/11/5(TM)5/11/11/5C5 r - - 0 1",
                [
                    _mv("f4", "f5", "m"),
                    {"cmd": "cancel"},
                    _mv("f4", "f5", "m"),
                    {"cmd": "commit"},
                ],
            ),
        ]
        for name, fen, actions in deploy_scenarios:
            ts_snap = oracle.call({"cmd": "reset", "fen": fen})
            py_game = CoTuLenh(fen)
            assert_equal_snapshot(
                f"deploy:{name}:init", ts_snap, py_snapshot(py_game), {"fen": fen}
            )
            for step_idx, action in enumerate(actions):
                cmd = action["cmd"]
                if cmd == "move":
                    ts_out = oracle.call({"cmd": "move", "move": action["move"]})
                    py_game.move(action["move"])
                    ts_snap = ts_out["snapshot"]
                elif cmd == "undo":
                    ts_snap = oracle.call({"cmd": "undo"})
                    py_game.undo()
                elif cmd == "commit":
                    ts_out = oracle.call({"cmd": "commit"})
                    py_res = py_game.commit_session()
                    assert ts_out["success"] == py_res.success
                    ts_snap = ts_out["snapshot"]
                elif cmd == "cancel":
                    ts_snap = oracle.call({"cmd": "cancel"})
                    py_game.cancel_session()
                assert_equal_snapshot(
                    f"deploy:{name}:step{step_idx}:{cmd}",
                    ts_snap,
                    py_snapshot(py_game),
                    {"fen": fen, "step": step_idx, "action": action},
                )
                stats["deploy_session_steps"] += 1

        # 3. Seeded random playouts with periodic undo checks and PGN round-trip
        rng = random.Random(seed)
        start_fens = [DEFAULT_POSITION] + [fen for _, fen in TACTICAL_FENS[1:11]]
        for game_idx in range(games):
            start_fen = start_fens[game_idx % len(start_fens)]
            ts_snap = oracle.call({"cmd": "reset", "fen": start_fen})
            py_game = CoTuLenh(start_fen, options=GameOptions())
            assert_equal_snapshot(
                f"fuzz:{game_idx}:init", ts_snap, py_snapshot(py_game), {"fen": start_fen}
            )
            played: list[dict[str, Any]] = []

            for ply in range(max_ply):
                if ts_snap["status"]["is_game_over"] or not ts_snap["legal_moves"]:
                    break

                chosen = _pick_weighted_move(rng, ts_snap["legal_moves"])
                move_obj = {
                    "from": chosen["from"],
                    "to": chosen["to"],
                    "piece": chosen["piece"]["type"],
                    "stay": "s" in chosen["flags"],
                    "deploy": "d" in chosen["flags"],
                }
                played.append(move_obj)

                ts_err: str | None = None
                py_err: str | None = None
                ts_out: dict[str, Any] | None = None
                try:
                    ts_out = oracle.call({"cmd": "move", "move": move_obj})
                except RuntimeError as exc:
                    ts_err = str(exc)
                try:
                    py_game.move(move_obj)
                except Exception as exc:
                    py_err = str(exc)

                if ts_err is not None or py_err is not None:
                    if ts_err is None or py_err is None:
                        raise AssertionError(
                            f"Error divergence in fuzz:{game_idx}:ply{ply} "
                            f"move={move_obj} TS_err={ts_err!r} PY_err={py_err!r}"
                        )
                    stats["error_parity_checks"] += 1
                    break

                assert ts_out is not None
                ts_snap = ts_out["snapshot"]
                py_snap = py_snapshot(py_game)
                assert_equal_snapshot(
                    f"fuzz:{game_idx}:ply{ply}",
                    ts_snap,
                    py_snap,
                    {"seed": seed, "game": game_idx, "start_fen": start_fen, "moves": played},
                )
                stats["total_moves_compared"] += 1

                # Periodically test undo + redo parity
                if ply % 10 == 4 and py_game.get_session() is None:
                    ts_undo = oracle.call({"cmd": "undo"})
                    py_game.undo()
                    assert_equal_snapshot(
                        f"fuzz:{game_idx}:ply{ply}:undo",
                        ts_undo,
                        py_snapshot(py_game),
                        {"seed": seed, "game": game_idx, "ply": ply},
                    )
                    stats["undo_checks"] += 1
                    ts_redo = oracle.call({"cmd": "move", "move": move_obj})
                    py_game.move(move_obj)
                    ts_snap = ts_redo["snapshot"]
                    assert_equal_snapshot(
                        f"fuzz:{game_idx}:ply{ply}:redo",
                        ts_snap,
                        py_snapshot(py_game),
                        {"seed": seed, "game": game_idx, "ply": ply},
                    )

            # End-of-game PGN export parity check (exact byte-for-byte match)
            if py_game.get_session() is None and played:
                ts_pgn_err: str | None = None
                py_pgn_err: str | None = None
                ts_pgn_str: str | None = None
                py_pgn_str: str | None = None
                try:
                    ts_pgn_str = oracle.call({"cmd": "pgn_export"})["pgn"]
                except RuntimeError as exc:
                    ts_pgn_err = str(exc)
                try:
                    py_pgn_str = py_game.pgn()
                except Exception as exc:
                    py_pgn_err = str(exc)

                if ts_pgn_err is not None or py_pgn_err is not None:
                    if ts_pgn_err is None or py_pgn_err is None:
                        raise AssertionError(
                            f"PGN export error divergence in game {game_idx}: "
                            f"TS_err={ts_pgn_err!r} PY_err={py_pgn_err!r}"
                        )
                    stats["error_parity_checks"] += 1
                else:
                    assert ts_pgn_str == py_pgn_str, (
                        f"PGN export mismatch in game {game_idx}:\n"
                        f"TS:\n{ts_pgn_str}\nPY:\n{py_pgn_str}"
                    )
                    stats["pgn_roundtrips"] += 1

            stats["fuzz_games"] += 1

        # 3b. Explicit PGN round-trip parity (export + load_pgn)
        oracle.call({"cmd": "reset", "fen": DEFAULT_POSITION})
        py_pgn_game = CoTuLenh(DEFAULT_POSITION)
        for san in ("Ic6", "Ic7", "Ed6", "Ed7"):
            oracle.call({"cmd": "move", "move": san})
            py_pgn_game.move(san)
        ts_rt = oracle.call({"cmd": "pgn_roundtrip"})
        py_exported = py_pgn_game.pgn()
        py_loaded = CoTuLenh()
        py_loaded.load_pgn(py_exported)
        assert ts_rt["pgn"] == py_exported
        assert ts_rt["fen"] == py_loaded.fen()
        assert ts_rt["history"] == py_loaded.history()
        stats["pgn_roundtrips"] += 1

        # 4. Perft checks
        for name, fen, depth in PERFT_CASES:
            ts_nodes = oracle.call({"cmd": "perft", "fen": fen, "depth": depth})["nodes"]
            py_nodes = py_perft(CoTuLenh(fen), depth)
            if ts_nodes != py_nodes:
                raise AssertionError(
                    f"Perft mismatch on {name} (depth={depth}): TS={ts_nodes}, PY={py_nodes}"
                )
            stats["perft_cases"] += 1
            stats["perft_nodes"] += py_nodes
    finally:
        oracle.close()

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TS vs Python differential tests.")
    parser.add_argument("--games", type=int, default=40)
    parser.add_argument("--max-ply", type=int, default=40)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    stats = run_differential_suite(games=args.games, max_ply=args.max_ply, seed=args.seed)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
