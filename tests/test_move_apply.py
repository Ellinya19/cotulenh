from __future__ import annotations

import pytest

from cotulenh.errors import CotulenhError, ErrorCode
from cotulenh.move_apply import (
    AttackerInfo,
    CaptureMoveCommand,
    CombinationMoveCommand,
    DeployMoveSequenceCommand,
    NormalMoveCommand,
    RemovePieceAction,
    StateUpdateAction,
    StayCaptureMoveCommand,
    SuicideCaptureMoveCommand,
    create_move_command,
)
from cotulenh.stacking import clone_piece, extract_pieces, has_commander
from cotulenh.types import (
    SQUARE_MAP,
    Color,
    GameOptions,
    GameStateMetadata,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    parse_square,
)
from tests.helpers import make_move, make_piece


class _StubMutableGame:
    def __init__(
        self,
        pieces: dict[Square, Piece] | None = None,
        *,
        turn: Color = Color.RED,
        options: GameOptions | None = None,
        attackers: list[AttackerInfo] | None = None,
    ) -> None:
        self._board: dict[int, Piece] = {}
        self._commanders: dict[Color, int] = {Color.RED: -1, Color.BLUE: -1}
        self._meta = GameStateMetadata(turn=turn, half_moves=0, move_number=1, fen="stub-fen-0")
        self._options = options or GameOptions()
        self._position_counts: dict[str, int] = {}
        self._attackers = attackers or []
        for sq, piece in (pieces or {}).items():
            self.put(piece, sq)

    def get(self, square: Square | int, piece_type: PieceType | None = None) -> Piece | None:
        piece = self._board.get(parse_square(square))
        if piece is None or piece_type is None:
            return piece
        if piece.type is piece_type:
            return piece
        for child in piece.carrying:
            if child.type is piece_type:
                return child
        return None

    def put(self, piece: Piece, square: Square, allow_combine: bool = False) -> bool:
        sq = SQUARE_MAP[square]
        cloned = clone_piece(piece)
        self._board[sq] = cloned
        if has_commander(cloned):
            self._commanders[cloned.color] = sq
        return True

    def remove(self, square: Square, piece_to_remove: Piece | None = None) -> Piece | None:
        sq = SQUARE_MAP[square]
        current = self._board.get(sq)
        if current is None:
            return None
        if piece_to_remove is not None:
            extracted, remaining = extract_pieces(current, piece_to_remove)
            if remaining is not None:
                self._board[sq] = remaining
            else:
                del self._board[sq]
            if has_commander(extracted):
                self._commanders[extracted.color] = -1
            return extracted
        del self._board[sq]
        if has_commander(current):
            self._commanders[current.color] = -1
        return current

    def fen(self, include_deploy_state: bool = True) -> str:
        return f"fen:{self._meta.turn.value}:{len(self._board)}"

    def get_metadata(self) -> GameStateMetadata:
        return self._meta

    def set_metadata(self, metadata: GameStateMetadata) -> None:
        self._meta = metadata

    def increment_position_count(self, fen: str) -> None:
        self._position_counts[fen] = self._position_counts.get(fen, 0) + 1

    def decrement_position_count(self, fen: str) -> None:
        count = self._position_counts.get(fen, 0)
        if count <= 1:
            self._position_counts.pop(fen, None)
        else:
            self._position_counts[fen] = count - 1

    def get_options(self) -> GameOptions:
        return self._options

    def get_commander_square(self, color: Color) -> int:
        return self._commanders[color]

    def get_attackers(self, square: int, attacker_color: Color) -> list[AttackerInfo]:
        return list(self._attackers)

    def get_heroic_status(
        self, square: Square | int, piece_type: PieceType | None = None
    ) -> bool:
        piece = self.get(square, piece_type)
        return piece.heroic if piece is not None else False

    def set_heroic_status(
        self, square: Square | int, piece_type: PieceType, heroic: bool
    ) -> bool:
        piece = self.get(square, piece_type)
        if piece is None:
            return False
        piece.heroic = heroic
        return True


def test_normal_and_capture_move_commands_execute_and_undo() -> None:
    game = _StubMutableGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "f12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "d2": make_piece(PieceType.TANK, Color.RED),
            "k2": make_piece(PieceType.INFANTRY, Color.RED),
            "d4": make_piece(PieceType.INFANTRY, Color.BLUE),
            "k12": make_piece(PieceType.INFANTRY, Color.BLUE),
        }
    )

    move = make_move(
        make_piece(PieceType.TANK, Color.RED),
        from_square=SQUARE_MAP["d2"],
        to_square=SQUARE_MAP["f2"],
        flags=MoveFlag.NORMAL,
    )
    cmd = create_move_command(game, move)
    assert isinstance(cmd, NormalMoveCommand)
    cmd.execute()
    assert game.get("d2") is None
    assert game.get("f2") == Piece(Color.RED, PieceType.TANK)
    cmd.undo()
    assert game.get("d2") == Piece(Color.RED, PieceType.TANK)
    assert game.get("f2") is None

    cap_move = make_move(
        make_piece(PieceType.TANK, Color.RED),
        from_square=SQUARE_MAP["d2"],
        to_square=SQUARE_MAP["d4"],
        flags=MoveFlag.CAPTURE,
    )
    cap_cmd = create_move_command(game, cap_move)
    assert isinstance(cap_cmd, CaptureMoveCommand)
    cap_cmd.execute()
    assert game.get("d2") is None
    assert game.get("d4") == Piece(Color.RED, PieceType.TANK)
    assert cap_cmd.move.captured == Piece(Color.BLUE, PieceType.INFANTRY)
    cap_cmd.undo()
    assert game.get("d2") == Piece(Color.RED, PieceType.TANK)
    assert game.get("d4") == Piece(Color.BLUE, PieceType.INFANTRY)


def test_stay_suicide_and_combination_commands() -> None:
    game = _StubMutableGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "f12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "e4": make_piece(PieceType.ARTILLERY, Color.RED),
            "b4": make_piece(PieceType.NAVY, Color.BLUE),
            "c3": make_piece(PieceType.AIR_FORCE, Color.RED),
            "c5": make_piece(PieceType.ANTI_AIR, Color.BLUE),
            "h4": make_piece(PieceType.TANK, Color.RED),
            "h5": make_piece(PieceType.INFANTRY, Color.RED),
        }
    )

    stay_cmd = create_move_command(
        game,
        make_move(
            make_piece(PieceType.ARTILLERY, Color.RED),
            from_square=SQUARE_MAP["e4"],
            to_square=SQUARE_MAP["b4"],
            flags=MoveFlag.STAY_CAPTURE,
        ),
    )
    assert isinstance(stay_cmd, StayCaptureMoveCommand)
    stay_cmd.execute()
    assert game.get("e4") == Piece(Color.RED, PieceType.ARTILLERY)
    assert game.get("b4") is None
    stay_cmd.undo()
    assert game.get("b4") == Piece(Color.BLUE, PieceType.NAVY)

    suicide_cmd = create_move_command(
        game,
        make_move(
            make_piece(PieceType.AIR_FORCE, Color.RED),
            from_square=SQUARE_MAP["c3"],
            to_square=SQUARE_MAP["c5"],
            flags=MoveFlag.SUICIDE_CAPTURE,
        ),
    )
    assert isinstance(suicide_cmd, SuicideCaptureMoveCommand)
    suicide_cmd.execute()
    assert game.get("c3") is None
    assert game.get("c5") is None
    suicide_cmd.undo()
    assert game.get("c3") == Piece(Color.RED, PieceType.AIR_FORCE)
    assert game.get("c5") == Piece(Color.BLUE, PieceType.ANTI_AIR)

    comb_cmd = create_move_command(
        game,
        make_move(
            make_piece(PieceType.TANK, Color.RED),
            from_square=SQUARE_MAP["h4"],
            to_square=SQUARE_MAP["h5"],
            flags=MoveFlag.COMBINATION,
            combined=make_piece(PieceType.INFANTRY, Color.RED),
        ),
    )
    assert isinstance(comb_cmd, CombinationMoveCommand)
    comb_cmd.execute()
    assert game.get("h4") is None
    h5 = game.get("h5")
    assert h5 is not None and h5.type is PieceType.TANK and len(h5.carrying) == 1
    comb_cmd.undo()
    assert game.get("h4") == Piece(Color.RED, PieceType.TANK)
    assert game.get("h5") == Piece(Color.RED, PieceType.INFANTRY)


def test_remove_piece_action_on_stack_and_deploy_sequence() -> None:
    stack = make_piece(
        PieceType.NAVY, Color.RED, carrying=[make_piece(PieceType.AIR_FORCE, Color.RED)]
    )
    game = _StubMutableGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "f12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "a1": stack,
            "k1": make_piece(PieceType.INFANTRY, Color.RED),
            "k12": make_piece(PieceType.INFANTRY, Color.BLUE),
        }
    )

    action = RemovePieceAction(game, SQUARE_MAP["a1"], make_piece(PieceType.AIR_FORCE, Color.RED))
    action.execute()
    assert game.get("a1") == Piece(Color.RED, PieceType.NAVY)
    action.undo()
    restored = game.get("a1")
    assert restored is not None and len(restored.carrying) == 1

    # DeployMoveSequenceCommand executes and undoes multiple commands atomically
    m1 = make_move(
        make_piece(PieceType.AIR_FORCE, Color.RED),
        from_square=SQUARE_MAP["a1"],
        to_square=SQUARE_MAP["c3"],
        flags=MoveFlag.DEPLOY,
    )
    m2 = make_move(
        make_piece(PieceType.NAVY, Color.RED),
        from_square=SQUARE_MAP["a1"],
        to_square=SQUARE_MAP["a2"],
        flags=MoveFlag.DEPLOY,
    )
    c1 = create_move_command(game, m1)
    c1.execute()
    c2 = create_move_command(game, m2)
    c2.execute()
    seq = DeployMoveSequenceCommand.create([c1, c2], [m1, m2])
    seq.undo()
    assert game.get("a2") is None
    assert game.get("c3") is None
    a1_after = game.get("a1")
    assert a1_after is not None and a1_after.type is PieceType.NAVY and len(a1_after.carrying) == 1


def test_promotions_state_update_and_errors() -> None:
    # Last Guard + Attacker heroic promotion + StateUpdateAction undo
    game = _StubMutableGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "f12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "d4": make_piece(PieceType.TANK, Color.RED),
            "k12": make_piece(PieceType.INFANTRY, Color.BLUE),
        },
        attackers=[AttackerInfo(square=SQUARE_MAP["f4"], type=PieceType.TANK)],
    )
    move = make_move(
        make_piece(PieceType.TANK, Color.RED),
        from_square=SQUARE_MAP["d4"],
        to_square=SQUARE_MAP["f4"],
        flags=MoveFlag.NORMAL,
    )
    cmd = create_move_command(game, move)
    state_action = StateUpdateAction(game, move)
    cmd.add_post_action(state_action)

    cmd.execute()
    assert game.get_heroic_status("f4", PieceType.TANK) is True
    assert game.get_heroic_status("k12", PieceType.INFANTRY) is True  # Blue Last Guard
    assert game.get_metadata().turn is Color.BLUE
    assert game.get_metadata().half_moves == 1

    cmd.undo()
    assert game.get_heroic_status("d4", PieceType.TANK) is False
    assert game.get_heroic_status("k12", PieceType.INFANTRY) is False
    assert game.get_metadata().turn is Color.RED
    assert game.get_metadata().half_moves == 0

    # Error on empty source square
    empty_game = _StubMutableGame()
    with pytest.raises(CotulenhError) as exc_info:
        NormalMoveCommand(empty_game, move)
    assert exc_info.value.code is ErrorCode.MOVE_PIECE_NOT_FOUND
