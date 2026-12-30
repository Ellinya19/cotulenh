"""Move result objects, multi-step deploy sessions, and piece recombination."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from cotulenh.errors import ErrorCode, create_error
from cotulenh.move_apply import (
    DeployMoveSequenceCommand,
    MoveApplyGameProtocol,
    MoveCommandInterface,
    MoveSequenceCommandInterface,
    StateUpdateAction,
    create_move_command,
)
from cotulenh.notation import make_san_piece, move_to_san_lan
from cotulenh.stacking import clone_piece, combine_pieces, flatten_piece
from cotulenh.types import (
    CAPTURE_MASK,
    FLAG_CHARS,
    Color,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    algebraic,
    get_movement_mask,
)

_ORDERED_FLAGS: Final[tuple[MoveFlag, ...]] = (
    MoveFlag.NORMAL,
    MoveFlag.CAPTURE,
    MoveFlag.STAY_CAPTURE,
    MoveFlag.SUICIDE_CAPTURE,
    MoveFlag.DEPLOY,
    MoveFlag.COMBINATION,
)


@dataclass(frozen=True, slots=True)
class RecombineOption:
    square: Square
    piece: PieceType


@dataclass(frozen=True, slots=True)
class DeployStateView:
    stack_square: Square
    turn: Color
    original_piece: Piece
    moved_pieces: list[Piece]
    remaining_pieces: list[Piece]
    stay_piece: Piece | None
    can_commit: bool
    is_complete: bool


@dataclass(frozen=True, slots=True)
class MoveResult:
    color: Color
    from_square: Square
    piece: Piece
    flags: str
    before: str
    after: str
    to: Square | dict[Square, Piece]
    captured: list[Piece] | None = None
    completed: bool = True
    stay: Piece | None = None
    san: str = ""
    lan: str = ""

    @property
    def is_deploy(self) -> bool:
        return FLAG_CHARS[MoveFlag.DEPLOY] in self.flags

    @property
    def is_capture(self) -> bool:
        return FLAG_CHARS[MoveFlag.CAPTURE] in self.flags

    @property
    def is_stay_capture(self) -> bool:
        return FLAG_CHARS[MoveFlag.STAY_CAPTURE] in self.flags

    @property
    def is_suicide_capture(self) -> bool:
        return FLAG_CHARS[MoveFlag.SUICIDE_CAPTURE] in self.flags

    def get_highlight_squares(self) -> list[Square]:
        if self.is_deploy and isinstance(self.to, dict):
            return [self.from_square, *self.to.keys()]
        if isinstance(self.to, str):
            return [self.from_square, self.to]
        return [self.from_square, *self.to.keys()]

    @classmethod
    def create(
        cls,
        *,
        color: Color,
        from_square: Square,
        to: Square | dict[Square, Piece],
        piece: Piece,
        flags: str,
        before: str,
        after: str,
        san: str,
        lan: str,
        captured: Piece | list[Piece] | None = None,
        stay: Piece | None = None,
        completed: bool = True,
    ) -> MoveResult:
        captured_list: list[Piece] | None = None
        if captured is not None:
            captured_list = captured if isinstance(captured, list) else flatten_piece(captured)
        return cls(
            color=color,
            from_square=from_square,
            piece=piece,
            flags=flags,
            before=before,
            after=after,
            to=to,
            captured=captured_list,
            completed=completed,
            stay=stay,
            san=san,
            lan=lan,
        )

    @staticmethod
    def calculate_deploy_san_lan(
        moves: Sequence[InternalMove],
        stack_square: int,
        stay: Piece | None,
    ) -> tuple[str, str]:
        moves_san = ",".join(move_to_san_lan(m)[0] for m in moves)
        stay_notation = make_san_piece(stay) if stay is not None else ""
        san_stay = f"{stay_notation}<" if stay is not None else ""
        san = f"{san_stay}{moves_san}"
        lan = f"{algebraic(stack_square)}:{stay_notation}:{moves_san}"
        return san, lan

    @staticmethod
    def flags_to_string(flags: MoveFlag) -> str:
        return "".join(FLAG_CHARS[flag] for flag in _ORDERED_FLAGS if flags & flag)

    @staticmethod
    def calculate_deploy_flags(moves: Sequence[InternalMove]) -> str:
        deploy_char = FLAG_CHARS[MoveFlag.DEPLOY]
        seen: list[str] = []
        for move in moves:
            for ch in MoveResult.flags_to_string(move.flags):
                if ch != deploy_char and ch not in seen:
                    seen.append(ch)
        return deploy_char + "".join(seen)


@dataclass(frozen=True, slots=True)
class CommitData:
    command: MoveCommandInterface | MoveSequenceCommandInterface
    result: MoveResult
    has_capture: bool


@dataclass(frozen=True, slots=True)
class CommitResult:
    success: bool
    reason: str | None = None
    result: MoveResult | None = None


@dataclass(frozen=True, slots=True)
class RecombineResult:
    success: bool
    result: MoveResult | None = None


class MoveSessionGameProtocol(MoveApplyGameProtocol, Protocol):
    def turn(self) -> Color: ...

    def get_session(self) -> MoveSession | None: ...

    def set_session(self, session: MoveSession | None) -> None: ...

    def clear_moves_cache(self) -> None: ...

    def get_legal_internal_moves(self) -> list[InternalMove]: ...

    def has_legal_moves_from(self, square: Square) -> bool: ...

    def is_commander_in_danger(self, color: Color) -> bool: ...

    def move(
        self,
        move: InternalMove,
        *,
        strict: bool = False,
        auto_commit: bool = True,
        legal: bool = True,
    ) -> MoveResult | None: ...

    def commit_session(self) -> CommitResult: ...

    def clone_from_fen(self, fen: str) -> MoveSessionGameProtocol: ...


def _clone_internal_move(move: InternalMove) -> InternalMove:
    return InternalMove(
        color=move.color,
        from_square=move.from_square,
        to_square=move.to_square,
        piece=clone_piece(move.piece),
        flags=move.flags,
        captured=clone_piece(move.captured),
        combined=clone_piece(move.combined),
    )


def _apply_recombine_to_moves(
    moves: Sequence[InternalMove],
    option: RecombineOption,
) -> list[InternalMove]:
    move_index = -1
    for idx, move in enumerate(moves):
        if algebraic(move.to_square) == option.square:
            move_index = idx
            break

    if move_index == -1:
        raise create_error(
            ErrorCode.MOVE_PIECE_NOT_FOUND,
            f"No move found targeting square {option.square}",
        )

    target_move = moves[move_index]
    stack_piece = Piece(color=target_move.piece.color, type=option.piece)
    combined_piece = combine_pieces([target_move.piece, stack_piece])
    if combined_piece is None:
        raise create_error(
            ErrorCode.COMBINATION_FAILED,
            f"Failed to combine {target_move.piece.type.value} with {option.piece.value}",
        )

    new_moves = [_clone_internal_move(m) for m in moves]
    new_moves[move_index].piece = combined_piece
    new_moves[move_index].combined = combined_piece
    return new_moves


def _replay_moves_on_game(game: MoveSessionGameProtocol, moves: Sequence[InternalMove]) -> bool:
    try:
        return all(game.move(move) is not None for move in moves)
    except Exception:
        session = game.get_session()
        if session is not None:
            session.cancel()
        return False


class MoveSession:
    def __init__(
        self,
        game: MoveSessionGameProtocol,
        *,
        stack_square: int,
        turn: Color,
        original_piece: Piece,
        is_deploy: bool,
    ) -> None:
        self._game = game
        self._stack_square = stack_square
        self._turn = turn
        self._original_piece = original_piece
        self._is_deploy = is_deploy
        self._before_fen = game.fen()
        self._before_moves = game.get_legal_internal_moves()
        self._commands: list[MoveCommandInterface] = []

    @classmethod
    def ensure(cls, game: MoveSessionGameProtocol, move: InternalMove) -> MoveSession:
        existing = game.get_session()
        if existing is not None:
            return existing

        stack_square = move.from_square
        original_piece = game.get(stack_square)
        if original_piece is None:
            raise create_error(
                ErrorCode.MOVE_NO_PIECE_TO_MOVE,
                f"No piece at {algebraic(stack_square)} to start move session",
            )

        session = cls(
            game,
            stack_square=stack_square,
            turn=game.turn(),
            original_piece=clone_piece(original_piece),
            is_deploy=bool(move.flags & MoveFlag.DEPLOY),
        )
        game.set_session(session)
        return session

    @property
    def stack_square(self) -> int:
        return self._stack_square

    @property
    def turn(self) -> Color:
        return self._turn

    @property
    def original_piece(self) -> Piece:
        return self._original_piece

    @property
    def is_deploy(self) -> bool:
        return self._is_deploy

    @property
    def start_fen(self) -> str:
        return self._before_fen

    @property
    def is_empty(self) -> bool:
        return len(self._commands) == 0

    @property
    def moves(self) -> list[InternalMove]:
        return [cmd.move for cmd in self._commands]

    @property
    def commands(self) -> list[MoveCommandInterface]:
        return list(self._commands)

    @property
    def remaining(self) -> list[Piece]:
        if not self._is_deploy:
            return []

        remaining = flatten_piece(self._original_piece)
        for move in self.moves:
            for deployed in flatten_piece(move.piece):
                for idx, candidate in enumerate(remaining):
                    if candidate.type is deployed.type:
                        remaining.pop(idx)
                        break
        return remaining

    @property
    def is_complete(self) -> bool:
        if not self._is_deploy:
            return len(self._commands) > 0
        if not self.remaining:
            return True
        return not self._game.has_legal_moves_from(algebraic(self._stack_square))

    def add_move(self, move: InternalMove) -> None:
        if self._is_deploy and not self.is_empty:
            target_square = algebraic(move.to_square)
            piece_type = move.piece.type
            if self.is_recombine_target(target_square, piece_type):
                self._execute_recombine(RecombineOption(square=target_square, piece=piece_type))
                return

        command = create_move_command(self._game, move)
        command.execute()
        self._commands.append(command)
        self._game.clear_moves_cache()

    def _execute_recombine(self, option: RecombineOption) -> None:
        saved_moves = list(self.moves)
        game = self._game
        self.cancel()

        try:
            modified_moves = _apply_recombine_to_moves(saved_moves, option)
            for mod_move in modified_moves:
                if game.move(mod_move) is None:
                    current = game.get_session()
                    if current is not None:
                        current.cancel()
                    for orig_move in saved_moves:
                        game.move(orig_move)
                    return
        except Exception:
            current = game.get_session()
            if current is not None:
                current.cancel()
            for orig_move in saved_moves:
                game.move(orig_move)

    def cancel(self) -> None:
        while self._commands:
            self.undo_last_move()

    def undo_last_move(self) -> InternalMove | None:
        if not self._commands:
            return None
        command = self._commands.pop()
        command.undo()
        self._game.clear_moves_cache()
        if self.is_empty:
            self._game.set_session(None)
        return command.move

    def _generate_deploy_commit_data(
        self, completed: bool
    ) -> tuple[MoveSequenceCommandInterface, MoveResult]:
        after_fen = self._game.fen(include_deploy_state=not completed)
        remaining = self.remaining
        stay = combine_pieces(remaining) if remaining else None

        captured: list[Piece] = [m.captured for m in self.moves if m.captured is not None]
        to_map: dict[Square, Piece] = {algebraic(m.to_square): m.piece for m in self.moves}

        san, lan = MoveResult.calculate_deploy_san_lan(self.moves, self._stack_square, stay)
        flags_str = MoveResult.calculate_deploy_flags(self.moves)

        deploy_command = DeployMoveSequenceCommand.create(list(self._commands), self.moves)
        deploy_result = MoveResult.create(
            color=self._turn,
            from_square=algebraic(self._stack_square),
            to=to_map,
            piece=self._original_piece,
            stay=stay,
            captured=captured if captured else None,
            flags=flags_str,
            before=self._before_fen,
            after=after_fen,
            san=san,
            lan=lan,
            completed=completed,
        )
        return deploy_command, deploy_result

    def _generate_standard_commit_data(
        self, completed: bool
    ) -> tuple[MoveCommandInterface, MoveResult]:
        command = self._commands[0]
        move = command.move
        san, lan = move_to_san_lan(move, self._before_moves)
        flags_str = MoveResult.flags_to_string(move.flags)

        result = MoveResult.create(
            color=move.color,
            from_square=algebraic(move.from_square),
            to=algebraic(move.to_square),
            piece=move.piece,
            captured=move.captured,
            flags=flags_str,
            before=self._before_fen,
            after=self._game.fen(),
            san=san,
            lan=lan,
            completed=completed,
        )
        return command, result

    def _generate_commit_data(
        self, completed: bool = True
    ) -> tuple[MoveCommandInterface | MoveSequenceCommandInterface, MoveResult]:
        if self._is_deploy:
            return self._generate_deploy_commit_data(completed)
        return self._generate_standard_commit_data(completed)

    def get_current_result(self) -> MoveResult:
        _, result = self._generate_commit_data(completed=False)
        return result

    def can_commit(self) -> bool:
        game = self._game
        us = self._turn

        if self._is_deploy:
            remaining_piece = game.get(self._stack_square)
            if remaining_piece is not None:
                mask = get_movement_mask(remaining_piece.type)
                if not mask[self._stack_square]:
                    return False

        if game.get_commander_square(us) == -1:
            return True

        return not game.is_commander_in_danger(us)

    def commit(self) -> CommitData:
        if not self.can_commit():
            raise create_error(
                ErrorCode.SESSION_INVALID_OPERATION,
                "Move sequence does not escape check. Commander still in danger.",
            )

        first_move = self.moves[0]
        has_capture = any(bool(m.flags & CAPTURE_MASK) for m in self.moves)
        state_action = StateUpdateAction(self._game, first_move, has_capture=has_capture)
        state_action.execute()

        command, result = self._generate_commit_data(completed=True)
        command.add_post_action(state_action)

        return CommitData(command=command, result=result, has_capture=has_capture)

    def to_fen_string(self) -> str:
        if not self._is_deploy:
            return self._before_fen

        remaining = self.remaining
        stay = combine_pieces(remaining) if remaining else None
        _, lan = MoveResult.calculate_deploy_san_lan(self.moves, self._stack_square, stay)
        unfinished = "..." if remaining else ""
        return f"{self._before_fen} {lan}{unfinished}"

    def is_recombine_target(self, target_square: Square, piece_type: PieceType) -> bool:
        if not self._is_deploy or self.is_empty:
            return False
        if piece_type is self._original_piece.type:
            return False

        is_deployed_sq = any(algebraic(m.to_square) == target_square for m in self.moves)
        is_remaining_piece = any(p.type is piece_type for p in self.remaining)
        return is_deployed_sq and is_remaining_piece

    def get_recombine_options(self) -> list[RecombineOption]:
        if not self._is_deploy or self.is_empty:
            return []

        remaining = self.remaining
        session_moves = self.moves
        if not remaining or not session_moves:
            return []

        valid_options: list[RecombineOption] = []
        start_fen = self.start_fen

        for remaining_piece in remaining:
            for move in session_moves:
                combined_piece = combine_pieces([move.piece, remaining_piece])
                if combined_piece is None:
                    continue
                if not get_movement_mask(combined_piece.type)[move.to_square]:
                    continue

                option = RecombineOption(
                    square=algebraic(move.to_square),
                    piece=remaining_piece.type,
                )
                try:
                    modified_moves = _apply_recombine_to_moves(session_moves, option)
                    test_game = self._game.clone_from_fen(start_fen)
                    if _replay_moves_on_game(test_game, modified_moves):
                        valid_options.append(option)
                except Exception:
                    continue

        return valid_options

    def generate_recombine_moves(
        self, filter_piece: PieceType | None = None
    ) -> list[InternalMove]:
        options = self.get_recombine_options()
        if not options:
            return []

        moves: list[InternalMove] = []
        remaining = self.remaining
        session_moves = self.moves

        for option in options:
            if filter_piece is not None and option.piece is not filter_piece:
                continue
            remaining_piece = next((p for p in remaining if p.type is option.piece), None)
            if remaining_piece is None:
                continue
            deployed_move = next(
                (m for m in session_moves if algebraic(m.to_square) == option.square),
                None,
            )
            if deployed_move is None:
                continue

            combined_piece = combine_pieces([deployed_move.piece, remaining_piece])
            moves.append(
                InternalMove(
                    color=self._turn,
                    from_square=self._stack_square,
                    to_square=deployed_move.to_square,
                    piece=remaining_piece,
                    flags=MoveFlag.DEPLOY | MoveFlag.COMBINATION,
                    combined=combined_piece,
                )
            )

        return moves

    def get_deploy_view(self) -> DeployStateView | None:
        if not self._is_deploy:
            return None

        remaining = self.remaining
        moved_pieces = [part for move in self.moves for part in flatten_piece(move.piece)]
        stay_piece = combine_pieces(remaining) if remaining else None

        return DeployStateView(
            stack_square=algebraic(self._stack_square),
            turn=self._turn,
            original_piece=self._original_piece,
            moved_pieces=moved_pieces,
            remaining_pieces=remaining,
            stay_piece=stay_piece,
            can_commit=self.can_commit(),
            is_complete=self.is_complete,
        )


def handle_move(
    game: MoveSessionGameProtocol,
    move: InternalMove,
    auto_commit: bool = True,
) -> MoveResult:
    session = MoveSession.ensure(game, move)
    session.add_move(move)

    if session.is_complete and auto_commit:
        commit_result = game.commit_session()
        if commit_result.success and commit_result.result is not None:
            return commit_result.result

    return session.get_current_result()


def try_recombine(
    game: MoveSessionGameProtocol,
    option: RecombineOption,
) -> RecombineResult:
    session = game.get_session()
    if session is None:
        return RecombineResult(success=False)

    saved_moves = list(session.moves)
    session.cancel()

    try:
        modified_moves = _apply_recombine_to_moves(saved_moves, option)
        last_result: MoveResult | None = None
        for move in modified_moves:
            last_result = game.move(move)
            if last_result is None:
                current = game.get_session()
                if current is not None:
                    current.cancel()
                return RecombineResult(success=False)

        current = game.get_session()
        if current is not None:
            return RecombineResult(success=True, result=current.get_current_result())
        return RecombineResult(success=True, result=last_result)
    except Exception:
        current = game.get_session()
        if current is not None:
            current.cancel()
        return RecombineResult(success=False)


__all__ = [
    "CommitData",
    "CommitResult",
    "DeployStateView",
    "MoveResult",
    "MoveSession",
    "MoveSessionGameProtocol",
    "RecombineOption",
    "RecombineResult",
    "handle_move",
    "try_recombine",
]
