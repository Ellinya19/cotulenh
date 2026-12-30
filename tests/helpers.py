from __future__ import annotations

from collections.abc import Sequence

from cotulenh.game import CoTuLenh
from cotulenh.move_session import MoveResult
from cotulenh.stacking import CARRIER_SLOTS
from cotulenh.types import (
    LAND_MASK,
    NAVY_MASK,
    SQUARE_MAP,
    Color,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
)


def validate_stack_setup(carrier_type: PieceType, carrying: Sequence[Piece]) -> None:
    slots = CARRIER_SLOTS.get(carrier_type, ())
    if not slots:
        raise ValueError(f"{carrier_type.value.upper()} cannot carry any pieces")
    if len(carrying) > len(slots):
        raise ValueError(
            f"{carrier_type.value.upper()} can carry at most {len(slots)} piece(s), "
            f"got {len(carrying)}"
        )

    if len(carrying) == 1:
        passenger = carrying[0]
        if not any(passenger.type in slot for slot in slots):
            raise ValueError(
                f"{carrier_type.value.upper()} cannot carry {passenger.type.value.upper()}"
            )
        return

    for idx, passenger in enumerate(carrying):
        if passenger.type not in slots[idx]:
            raise ValueError(
                f"{carrier_type.value.upper()} slot {idx + 1} cannot carry "
                f"{passenger.type.value.upper()}"
            )


def validate_terrain_setup(piece_type: PieceType, square: Square) -> None:
    sq = SQUARE_MAP.get(square)
    if sq is None:
        raise ValueError(f"Invalid square {square!r}")
    if piece_type is PieceType.AIR_FORCE:
        return
    if piece_type is PieceType.NAVY:
        if not NAVY_MASK[sq]:
            raise ValueError(f"NAVY cannot be placed on pure land square {square}")
        return
    if not LAND_MASK[sq]:
        raise ValueError(
            f"{piece_type.value.upper()} cannot be placed on pure navy square {square}"
        )


def make_piece(
    piece_type: PieceType,
    color: Color = Color.RED,
    heroic: bool = False,
    carrying: Sequence[Piece] = (),
) -> Piece:
    if carrying:
        validate_stack_setup(piece_type, carrying)
    return Piece(color=color, type=piece_type, carrying=list(carrying), heroic=heroic)


def make_move(
    piece: Piece,
    *,
    color: Color = Color.RED,
    from_square: int = 0,
    to_square: int = 1,
    flags: MoveFlag = MoveFlag.NORMAL,
    captured: Piece | None = None,
    combined: Piece | None = None,
) -> InternalMove:
    return InternalMove(
        color=color,
        from_square=from_square,
        to_square=to_square,
        piece=piece,
        flags=flags,
        captured=captured,
        combined=combined,
    )


def setup_game_basic() -> CoTuLenh:
    game = CoTuLenh()
    game.clear()
    game.put(make_piece(PieceType.COMMANDER, Color.RED), "f1")
    game.put(make_piece(PieceType.COMMANDER, Color.BLUE), "g12")
    game.put(make_piece(PieceType.INFANTRY, Color.RED), "k1")
    game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "k12")
    return game


def place_at(game: CoTuLenh, piece: Piece, square: Square) -> None:
    validate_terrain_setup(piece.type, square)
    game.put(piece, square)


def find_move(
    moves: Sequence[MoveResult],
    from_square: Square,
    to_square: Square,
) -> MoveResult | None:
    for move in moves:
        if move.from_square != from_square:
            continue
        if isinstance(move.to, dict):
            if to_square in move.to:
                return move
        elif move.to == to_square:
            return move
    return None


def find_verbose_move(
    moves: Sequence[MoveResult],
    from_square: Square,
    to_square: Square,
    *,
    piece: PieceType | None = None,
    is_deploy: bool | None = None,
    is_stay_capture: bool | None = None,
) -> MoveResult | None:
    for move in moves:
        if move.from_square != from_square:
            continue
        if isinstance(move.to, dict):
            if to_square not in move.to:
                continue
        elif move.to != to_square:
            continue
        if piece is not None and move.piece.type is not piece:
            continue
        if is_deploy is not None and move.is_deploy is not is_deploy:
            continue
        if is_stay_capture is not None and not (
            move.captured is not None and move.is_stay_capture is is_stay_capture
        ):
            continue
        return move
    return None


def get_destination_squares(moves: Sequence[MoveResult]) -> list[Square]:
    dests: list[Square] = []
    for move in moves:
        if isinstance(move.to, dict):
            dests.extend(move.to.keys())
        else:
            dests.append(move.to)
    return sorted(dests)
