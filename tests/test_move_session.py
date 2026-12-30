from __future__ import annotations

import pytest

from cotulenh.errors import CotulenhError, ErrorCode
from cotulenh.move_apply import AttackerInfo
from cotulenh.move_session import (
    CommitResult,
    MoveResult,
    MoveSession,
    RecombineOption,
    handle_move,
    try_recombine,
)
from cotulenh.stacking import clone_piece, extract_pieces, has_commander
from cotulenh.types import (
    SQUARE_MAP,
    Color,
    GameOptions,
    GameStateMetadata,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    parse_square,
)
from tests.helpers import make_move, make_piece


class _StubSessionGame:
    def __init__(
        self,
        pieces: dict[Square, Piece] | None = None,
        *,
        turn: Color = Color.RED,
        commander_in_danger: bool = False,
        has_moves: bool = True,
    ) -> None:
        self._board: dict[int, Piece] = {}
        self._commanders: dict[Color, int] = {Color.RED: -1, Color.BLUE: -1}
        self._meta = GameStateMetadata(turn=turn, half_moves=0, move_number=1, fen="base-fen")
        self._session: MoveSession | None = None
        self._options = GameOptions()
        self._commander_in_danger = commander_in_danger
        self._has_moves = has_moves
        self._pos_counts: dict[str, int] = {}
        self._initial_pieces = {sq: clone_piece(p) for sq, p in (pieces or {}).items()}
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
        if include_deploy_state and self._session is not None and self._session.is_deploy:
            return self._session.to_fen_string()
        return f"fen-{self._meta.turn.value}-{len(self._board)}"

    def get_metadata(self) -> GameStateMetadata:
        return self._meta

    def set_metadata(self, metadata: GameStateMetadata) -> None:
        self._meta = metadata

    def increment_position_count(self, fen: str) -> None:
        self._pos_counts[fen] = self._pos_counts.get(fen, 0) + 1

    def decrement_position_count(self, fen: str) -> None:
        self._pos_counts[fen] = max(0, self._pos_counts.get(fen, 0) - 1)

    def get_options(self) -> GameOptions:
        return self._options

    def get_commander_square(self, color: Color) -> int:
        return self._commanders[color]

    def get_attackers(self, square: int, attacker_color: Color) -> list[AttackerInfo]:
        return []

    def get_heroic_status(
        self, square: Square | int, piece_type: PieceType | None = None
    ) -> bool:
        p = self.get(square, piece_type)
        return p.heroic if p is not None else False

    def set_heroic_status(
        self, square: Square | int, piece_type: PieceType, heroic: bool
    ) -> bool:
        p = self.get(square, piece_type)
        if p is None:
            return False
        p.heroic = heroic
        return True

    def turn(self) -> Color:
        return self._meta.turn

    def get_session(self) -> MoveSession | None:
        return self._session

    def set_session(self, session: MoveSession | None) -> None:
        self._session = session

    def clear_moves_cache(self) -> None:
        pass

    def get_legal_internal_moves(self) -> list[InternalMove]:
        return []

    def has_legal_moves_from(self, square: Square) -> bool:
        return self._has_moves

    def is_commander_in_danger(self, color: Color) -> bool:
        return self._commander_in_danger

    def move(
        self,
        move: InternalMove,
        *,
        strict: bool = False,
        auto_commit: bool = True,
        legal: bool = True,
    ) -> MoveResult | None:
        return handle_move(self, move, auto_commit=auto_commit)

    def commit_session(self) -> CommitResult:
        if self._session is None:
            return CommitResult(success=False, reason="No active session")
        try:
            data = self._session.commit()
            self._session = None
            return CommitResult(success=True, result=data.result)
        except CotulenhError as exc:
            return CommitResult(success=False, reason=exc.message)

    def clone_from_fen(self, fen: str) -> _StubSessionGame:
        return _StubSessionGame(self._initial_pieces, turn=Color.RED)


def test_move_result_helpers_and_flags() -> None:
    assert MoveResult.flags_to_string(MoveFlag.NORMAL) == "n"
    assert MoveResult.flags_to_string(MoveFlag.DEPLOY | MoveFlag.CAPTURE) == "cd"

    m1 = make_move(
        make_piece(PieceType.AIR_FORCE),
        from_square=SQUARE_MAP["c3"],
        to_square=SQUARE_MAP["c4"],
        flags=MoveFlag.DEPLOY | MoveFlag.CAPTURE,
    )
    m2 = make_move(
        make_piece(PieceType.TANK),
        from_square=SQUARE_MAP["c3"],
        to_square=SQUARE_MAP["d3"],
        flags=MoveFlag.DEPLOY | MoveFlag.NORMAL,
    )
    assert MoveResult.calculate_deploy_flags([m1, m2]) == "dcn"

    san, lan = MoveResult.calculate_deploy_san_lan(
        [m1, m2], SQUARE_MAP["c3"], make_piece(PieceType.NAVY)
    )
    assert san == "N<F>xc4,T>d3"
    assert lan == "c3:N:F>xc4,T>d3"

    res = MoveResult.create(
        color=Color.RED,
        from_square="c3",
        to={"c4": make_piece(PieceType.AIR_FORCE), "d3": make_piece(PieceType.TANK)},
        piece=make_piece(PieceType.NAVY),
        flags="dcn",
        before="b",
        after="a",
        san=san,
        lan=lan,
        captured=make_piece(PieceType.TANK, Color.BLUE, carrying=[make_piece(PieceType.INFANTRY)]),
    )
    assert res.is_deploy and res.is_capture
    assert not res.is_stay_capture and not res.is_suicide_capture
    assert res.get_highlight_squares() == ["c3", "c4", "d3"]
    assert res.captured is not None and len(res.captured) == 2


def test_deploy_session_lifecycle_undo_and_commit() -> None:
    stack = make_piece(
        PieceType.NAVY,
        Color.RED,
        carrying=[make_piece(PieceType.AIR_FORCE), make_piece(PieceType.TANK)],
    )
    game = _StubSessionGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "c3": stack,
            "k1": make_piece(PieceType.INFANTRY, Color.RED),
            "k12": make_piece(PieceType.INFANTRY, Color.BLUE),
        }
    )

    m_af = make_move(
        make_piece(PieceType.AIR_FORCE),
        from_square=SQUARE_MAP["c3"],
        to_square=SQUARE_MAP["c4"],
        flags=MoveFlag.DEPLOY,
    )
    res1 = handle_move(game, m_af)
    assert not res1.completed
    assert res1.san == "(NT)<F>c4"

    session = game.get_session()
    assert session is not None
    assert [p.type for p in session.remaining] == [PieceType.NAVY, PieceType.TANK]
    assert session.to_fen_string().endswith("c3:(NT):F>c4...")

    view = session.get_deploy_view()
    assert view is not None
    assert view.stack_square == "c3"
    assert view.can_commit is True
    assert view.is_complete is False

    # Undo last move empties session and clears it from game
    undone = session.undo_last_move()
    assert undone == m_af
    assert game.get_session() is None
    restored = game.get("c3")
    assert restored is not None and len(restored.carrying) == 2

    # Deploy all 3 pieces -> auto-commit switches turn to BLUE
    handle_move(game, m_af)
    handle_move(
        game,
        make_move(
            make_piece(PieceType.TANK),
            from_square=SQUARE_MAP["c3"],
            to_square=SQUARE_MAP["d3"],
            flags=MoveFlag.DEPLOY,
        ),
    )
    final_res = handle_move(
        game,
        make_move(
            make_piece(PieceType.NAVY),
            from_square=SQUARE_MAP["c3"],
            to_square=SQUARE_MAP["c2"],
            flags=MoveFlag.DEPLOY,
        ),
    )
    assert final_res.completed is True
    assert game.get_session() is None
    assert game.turn() is Color.BLUE


def test_session_terrain_check_commander_danger_and_recombine() -> None:
    # Navy leaves pure water a3 leaving Tank behind -> can_commit MUST be False
    water_stack = make_piece(
        PieceType.NAVY, Color.RED, carrying=[make_piece(PieceType.TANK)]
    )
    water_game = _StubSessionGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "a3": water_stack,
        }
    )
    handle_move(
        water_game,
        make_move(
            make_piece(PieceType.NAVY),
            from_square=SQUARE_MAP["a3"],
            to_square=SQUARE_MAP["a5"],
            flags=MoveFlag.DEPLOY,
        ),
    )
    session = water_game.get_session()
    assert session is not None
    assert session.can_commit() is False
    with pytest.raises(CotulenhError) as exc_info:
        session.commit()
    assert exc_info.value.code is ErrorCode.SESSION_INVALID_OPERATION

    # Recombine Tank onto deployed Navy at c5
    coastal_game = _StubSessionGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "c3": water_stack,
        }
    )
    handle_move(
        coastal_game,
        make_move(
            make_piece(PieceType.NAVY),
            from_square=SQUARE_MAP["c3"],
            to_square=SQUARE_MAP["c5"],
            flags=MoveFlag.DEPLOY,
        ),
    )
    coastal_session = coastal_game.get_session()
    assert coastal_session is not None
    assert coastal_session.is_recombine_target("c5", PieceType.TANK) is True
    assert coastal_session.is_recombine_target("c5", PieceType.NAVY) is False

    recomb_moves = coastal_session.generate_recombine_moves()
    assert len(recomb_moves) == 1
    assert recomb_moves[0].flags == (MoveFlag.DEPLOY | MoveFlag.COMBINATION)

    res = try_recombine(coastal_game, RecombineOption(square="c5", piece=PieceType.TANK))
    assert res.success is True
    c5_piece = coastal_game.get("c5")
    assert c5_piece is not None and c5_piece.type is PieceType.NAVY
    assert len(c5_piece.carrying) == 1 and c5_piece.carrying[0].type is PieceType.TANK
