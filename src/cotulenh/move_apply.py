"""Atomic board actions, move commands, undo support, and heroic promotions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from cotulenh.errors import ErrorCode, create_error
from cotulenh.stacking import clone_piece, combine_pieces
from cotulenh.types import (
    CAPTURE_MASK,
    VALID_SQUARES,
    Color,
    GameOptions,
    GameStateMetadata,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    algebraic,
    swap_color,
)


@dataclass(frozen=True, slots=True)
class AttackerInfo:
    square: int
    type: PieceType


class MoveApplyGameProtocol(Protocol):
    def get(self, square: Square | int, piece_type: PieceType | None = None) -> Piece | None: ...

    def put(self, piece: Piece, square: Square, allow_combine: bool = False) -> bool: ...

    def remove(self, square: Square, piece_to_remove: Piece | None = None) -> Piece | None: ...

    def fen(self, include_deploy_state: bool = True) -> str: ...

    def get_metadata(self) -> GameStateMetadata: ...

    def set_metadata(self, metadata: GameStateMetadata) -> None: ...

    def increment_position_count(self, fen: str) -> None: ...

    def decrement_position_count(self, fen: str) -> None: ...

    def get_options(self) -> GameOptions: ...

    def get_commander_square(self, color: Color) -> int: ...

    def get_attackers(self, square: int, attacker_color: Color) -> list[AttackerInfo]: ...

    def get_heroic_status(
        self, square: Square | int, piece_type: PieceType | None = None
    ) -> bool: ...

    def set_heroic_status(
        self, square: Square | int, piece_type: PieceType, heroic: bool
    ) -> bool: ...


class AtomicMoveAction(Protocol):
    def execute(self) -> None: ...

    def undo(self) -> None: ...


class MoveCommandInterface(AtomicMoveAction, Protocol):
    @property
    def move(self) -> InternalMove: ...

    def add_post_action(self, action: AtomicMoveAction) -> None: ...


class MoveSequenceCommandInterface(AtomicMoveAction, Protocol):
    @property
    def moves(self) -> list[InternalMove]: ...

    def add_post_action(self, action: AtomicMoveAction) -> None: ...


class RemovePieceAction:
    def __init__(
        self,
        game: MoveApplyGameProtocol,
        square: int,
        piece_to_remove: Piece | None = None,
    ) -> None:
        self._game = game
        self._square = square
        self._piece_to_remove = piece_to_remove
        self._original_piece: Piece | None = None

    def execute(self) -> None:
        piece = self._game.get(self._square)
        if piece is None:
            if self._piece_to_remove is not None:
                alg = algebraic(self._square)
                raise create_error(
                    ErrorCode.MOVE_PIECE_NOT_FOUND,
                    f"No piece at {alg} to remove from",
                    {"square": alg},
                )
            return

        self._original_piece = clone_piece(piece)
        self._game.remove(algebraic(self._square), self._piece_to_remove)

    def undo(self) -> None:
        if self._original_piece is None:
            return
        alg = algebraic(self._square)
        if not self._game.put(clone_piece(self._original_piece), alg):
            raise create_error(
                ErrorCode.INTERNAL_INCONSISTENCY,
                f"Failed to restore piece at {alg}",
                {"square": alg, "piece": self._original_piece},
            )


class PlacePieceAction:
    def __init__(
        self,
        game: MoveApplyGameProtocol,
        square: int,
        piece: Piece,
    ) -> None:
        self._game = game
        self._square = square
        self._piece = piece
        self._existing_piece: Piece | None = None

    def execute(self) -> None:
        existing = self._game.get(self._square)
        if existing is not None:
            self._existing_piece = clone_piece(existing)
        alg = algebraic(self._square)
        if not self._game.put(clone_piece(self._piece), alg):
            raise create_error(
                ErrorCode.BOARD_INVALID_SQUARE,
                f"Place piece fail:{alg}",
                {"piece": self._piece, "square": alg},
            )

    def undo(self) -> None:
        alg = algebraic(self._square)
        if self._existing_piece is not None:
            self._game.remove(alg)
            if not self._game.put(clone_piece(self._existing_piece), alg):
                raise create_error(
                    ErrorCode.BOARD_INVALID_SQUARE,
                    f"Place piece fail (undo):{alg}",
                    {"piece": self._existing_piece, "square": alg},
                )
        else:
            self._game.remove(alg)


class StateUpdateAction:
    def __init__(
        self,
        game: MoveApplyGameProtocol,
        move: InternalMove,
        pre_calculated_fen: str | None = None,
        *,
        has_capture: bool | None = None,
    ) -> None:
        self._game = game
        self._move = move
        self._pre_calculated_fen = pre_calculated_fen
        self._has_capture = has_capture
        self._old_state = game.get_metadata()
        self._added_fen: str | None = None

    def execute(self) -> None:
        us = self._old_state.turn
        them = swap_color(us)
        has_capture = (
            self._has_capture
            if self._has_capture is not None
            else bool(self._move.flags & CAPTURE_MASK)
        )
        new_half_moves = 0 if has_capture else self._old_state.half_moves + 1
        new_move_number = (
            self._old_state.move_number + 1
            if us is Color.BLUE
            else self._old_state.move_number
        )

        self._game.set_metadata(
            GameStateMetadata(
                half_moves=new_half_moves,
                turn=them,
                move_number=new_move_number,
                fen=self._old_state.fen,
            )
        )

        fen = (
            self._added_fen
            or self._pre_calculated_fen
            or self._game.fen(include_deploy_state=False)
        )
        self._added_fen = fen

        self._game.set_metadata(
            GameStateMetadata(
                half_moves=new_half_moves,
                turn=them,
                move_number=new_move_number,
                fen=fen,
            )
        )
        self._game.increment_position_count(fen)

    def undo(self) -> None:
        if self._added_fen is not None:
            self._game.decrement_position_count(self._added_fen)
        self._game.set_metadata(self._old_state)


class SetHeroicAction:
    def __init__(
        self,
        game: MoveApplyGameProtocol,
        square: int,
        piece_type: PieceType,
        set_heroic: bool = True,
    ) -> None:
        self._game = game
        self._square = square
        self._piece_type = piece_type
        self._set_heroic = set_heroic
        self._was_heroic: bool = False

    def execute(self) -> None:
        piece = self._game.get(self._square, self._piece_type)
        if piece is None:
            return
        self._was_heroic = piece.heroic
        self._game.set_heroic_status(self._square, self._piece_type, self._set_heroic)

    def undo(self) -> None:
        self._game.set_heroic_status(self._square, self._piece_type, self._was_heroic)


class LazyAction:
    def __init__(self, factory: Callable[[], list[AtomicMoveAction]]) -> None:
        self._factory = factory
        self._executed_actions: list[AtomicMoveAction] | None = None

    def execute(self) -> None:
        if self._executed_actions is None:
            self._executed_actions = self._factory()
        for action in self._executed_actions:
            action.execute()

    def undo(self) -> None:
        if self._executed_actions is None:
            return
        for action in reversed(self._executed_actions):
            action.undo()


def check_and_promote_attackers(
    game: MoveApplyGameProtocol,
    move: InternalMove,
) -> list[AtomicMoveAction]:
    actions: list[AtomicMoveAction] = []
    us = move.color
    them = swap_color(us)
    them_commander_sq = game.get_commander_square(them)
    if them_commander_sq == -1:
        return actions

    attackers = game.get_attackers(them_commander_sq, us)
    if not attackers:
        return actions

    processed: set[tuple[int, PieceType]] = set()
    for attacker in attackers:
        key = (attacker.square, attacker.type)
        if key in processed:
            continue
        processed.add(key)

        if not game.get_heroic_status(attacker.square, attacker.type):
            actions.append(SetHeroicAction(game, attacker.square, attacker.type, True))

    return actions


def _is_eligible_for_last_guard(game: MoveApplyGameProtocol, color: Color) -> bool:
    non_commander_count = 0
    for sq in VALID_SQUARES:
        piece = game.get(sq)
        if piece is None or piece.color is not color or piece.type is PieceType.COMMANDER:
            continue
        if piece.carrying:
            return False
        non_commander_count += 1
        if non_commander_count > 1:
            return False
    return non_commander_count == 1


def _find_last_guard(
    game: MoveApplyGameProtocol, color: Color
) -> tuple[int, PieceType, bool] | None:
    for sq in VALID_SQUARES:
        piece = game.get(sq)
        if piece is not None and piece.color is color and piece.type is not PieceType.COMMANDER:
            return sq, piece.type, piece.heroic
    return None


def check_and_promote_last_guard(game: MoveApplyGameProtocol) -> list[AtomicMoveAction]:
    actions: list[AtomicMoveAction] = []
    for color in (Color.RED, Color.BLUE):
        if not _is_eligible_for_last_guard(game, color):
            continue
        guard = _find_last_guard(game, color)
        if guard is not None:
            sq, piece_type, is_heroic = guard
            if not is_heroic:
                actions.append(SetHeroicAction(game, sq, piece_type, True))
    return actions


class MoveCommand(ABC):
    def __init__(self, game: MoveApplyGameProtocol, move_data: InternalMove) -> None:
        self._game = game
        self.move = InternalMove(
            color=move_data.color,
            from_square=move_data.from_square,
            to_square=move_data.to_square,
            piece=move_data.piece,
            flags=move_data.flags,
            captured=move_data.captured,
            combined=move_data.combined,
        )
        self._actions: list[AtomicMoveAction] = []
        self._validate()
        self._build_actions()
        self._inject_default_post_actions()

    def _validate(self) -> None:
        if self._game.get(self.move.from_square) is None:
            raise create_error(
                ErrorCode.MOVE_PIECE_NOT_FOUND,
                f"Build Move Error: No piece to move at {algebraic(self.move.from_square)}",
                {"move": self.move},
            )

    @abstractmethod
    def _build_actions(self) -> None: ...

    def _inject_default_post_actions(self) -> None:
        self._actions.append(LazyAction(lambda: check_and_promote_attackers(self._game, self.move)))
        if not self._game.get_options().skip_last_guard_promotion:
            self._actions.append(LazyAction(lambda: check_and_promote_last_guard(self._game)))

    def execute(self) -> None:
        for action in self._actions:
            action.execute()

    def undo(self) -> None:
        for action in reversed(self._actions):
            action.undo()

    def add_post_action(self, action: AtomicMoveAction) -> None:
        self._actions.append(action)


class NormalMoveCommand(MoveCommand):
    def _build_actions(self) -> None:
        moved_piece = clone_piece(self.move.piece)
        self._actions.append(RemovePieceAction(self._game, self.move.from_square, moved_piece))
        self._actions.append(PlacePieceAction(self._game, self.move.to_square, moved_piece))


class CaptureMoveCommand(MoveCommand):
    def _build_actions(self) -> None:
        them = swap_color(self.move.color)
        moved_piece = clone_piece(self.move.piece)

        captured_piece = self._game.get(self.move.to_square)
        if captured_piece is None or captured_piece.color is not them:
            raise create_error(
                ErrorCode.CAPTURE_INVALID_TARGET,
                f"Build CaptureMove Error: Capture target invalid {algebraic(self.move.to_square)}",
                {"move": self.move},
            )

        self.move.captured = captured_piece
        self._actions.append(RemovePieceAction(self._game, self.move.from_square, moved_piece))
        self._actions.append(RemovePieceAction(self._game, self.move.to_square))
        self._actions.append(PlacePieceAction(self._game, self.move.to_square, moved_piece))


class CombinationMoveCommand(MoveCommand):
    def _build_actions(self) -> None:
        moving_piece = clone_piece(self.move.piece)
        target_piece = self._game.get(self.move.to_square)

        if (
            target_piece is None
            or not (self.move.flags & MoveFlag.COMBINATION)
            or self.move.combined is None
        ):
            raise create_error(
                ErrorCode.SESSION_INVALID_OPERATION,
                "Invalid state for combination move",
                {"move": self.move},
            )

        combined_piece = combine_pieces([moving_piece, target_piece])
        if combined_piece is None:
            raise create_error(
                ErrorCode.COMBINATION_FAILED,
                "Failed to create combined piece",
                {"move": self.move},
            )

        self.move.combined = combined_piece
        self._actions.append(RemovePieceAction(self._game, self.move.from_square, moving_piece))
        self._actions.append(PlacePieceAction(self._game, self.move.to_square, combined_piece))


class StayCaptureMoveCommand(MoveCommand):
    def _build_actions(self) -> None:
        them = swap_color(self.move.color)
        target_sq = self.move.to_square

        captured_piece = self._game.get(target_sq)
        if captured_piece is None or captured_piece.color is not them:
            alg = algebraic(target_sq)
            raise create_error(
                ErrorCode.CAPTURE_INVALID_TARGET,
                f"Build StayCapture Error: Target invalid {alg}",
                {"move": self.move, "target_sq": alg},
            )

        self.move.captured = captured_piece
        self._actions.append(RemovePieceAction(self._game, target_sq))


class SuicideCaptureMoveCommand(MoveCommand):
    def _build_actions(self) -> None:
        them = swap_color(self.move.color)
        target_sq = self.move.to_square
        piece_at_from = clone_piece(self.move.piece)

        captured_piece = self._game.get(target_sq)
        if captured_piece is None or captured_piece.color is not them:
            alg = algebraic(target_sq)
            raise create_error(
                ErrorCode.CAPTURE_INVALID_TARGET,
                f"Build SuicideCapture Error: Target invalid {alg}",
                {"move": self.move, "target_sq": alg},
            )

        self.move.captured = captured_piece
        self._actions.append(RemovePieceAction(self._game, self.move.from_square, piece_at_from))
        self._actions.append(RemovePieceAction(self._game, target_sq))


class DeployMoveSequenceCommand:
    def __init__(
        self,
        moves: list[InternalMove],
        commands: list[AtomicMoveAction],
    ) -> None:
        self.moves = moves
        self._commands = list(commands)

    @classmethod
    def create(
        cls,
        commands: list[AtomicMoveAction],
        moves: list[InternalMove],
    ) -> DeployMoveSequenceCommand:
        return cls(moves=moves, commands=commands)

    def execute(self) -> None:
        for command in self._commands:
            command.execute()

    def undo(self) -> None:
        for command in reversed(self._commands):
            command.undo()

    def add_post_action(self, action: AtomicMoveAction) -> None:
        self._commands.append(action)


def create_move_command(game: MoveApplyGameProtocol, move: InternalMove) -> MoveCommand:
    if move.flags & MoveFlag.SUICIDE_CAPTURE:
        return SuicideCaptureMoveCommand(game, move)
    if move.flags & MoveFlag.STAY_CAPTURE:
        return StayCaptureMoveCommand(game, move)
    if move.flags & MoveFlag.COMBINATION:
        return CombinationMoveCommand(game, move)
    if move.flags & MoveFlag.CAPTURE:
        return CaptureMoveCommand(game, move)
    return NormalMoveCommand(game, move)


__all__ = [
    "AtomicMoveAction",
    "AttackerInfo",
    "CaptureMoveCommand",
    "CombinationMoveCommand",
    "DeployMoveSequenceCommand",
    "LazyAction",
    "MoveApplyGameProtocol",
    "MoveCommand",
    "MoveCommandInterface",
    "MoveSequenceCommandInterface",
    "NormalMoveCommand",
    "PlacePieceAction",
    "RemovePieceAction",
    "SetHeroicAction",
    "StateUpdateAction",
    "StayCaptureMoveCommand",
    "SuicideCaptureMoveCommand",
    "check_and_promote_attackers",
    "check_and_promote_last_guard",
    "create_move_command",
]
