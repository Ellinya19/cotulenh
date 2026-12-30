"""Clean-room piece stacking rules and stack manipulation utilities."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Final, NamedTuple, overload

from cotulenh.types import Piece, PieceType

CARRIER_SLOTS: Final[Mapping[PieceType, tuple[frozenset[PieceType], ...]]] = MappingProxyType(
    {
        PieceType.NAVY: (
            frozenset({PieceType.AIR_FORCE}),
            frozenset(
                {
                    PieceType.COMMANDER,
                    PieceType.INFANTRY,
                    PieceType.MILITIA,
                    PieceType.TANK,
                }
            ),
        ),
        PieceType.AIR_FORCE: (
            frozenset({PieceType.TANK}),
            frozenset({PieceType.COMMANDER, PieceType.INFANTRY, PieceType.MILITIA}),
        ),
        PieceType.TANK: (
            frozenset({PieceType.COMMANDER, PieceType.INFANTRY, PieceType.MILITIA}),
        ),
        PieceType.ENGINEER: (
            frozenset({PieceType.ARTILLERY, PieceType.ANTI_AIR, PieceType.MISSILE}),
        ),
        PieceType.HEADQUARTER: (frozenset({PieceType.COMMANDER}),),
    }
)


def _build_valid_formations() -> Mapping[frozenset[PieceType], tuple[PieceType, ...]]:
    formations: dict[frozenset[PieceType], tuple[PieceType, ...]] = {
        frozenset({piece_type}): (piece_type,) for piece_type in PieceType
    }

    for carrier, slots in CARRIER_SLOTS.items():
        for slot in slots:
            for passenger in slot:
                formations[frozenset({carrier, passenger})] = (carrier, passenger)

        if len(slots) == 2:
            slot_one, slot_two = slots
            for first in slot_one:
                for second in slot_two:
                    if first is not second:
                        formations[frozenset({carrier, first, second})] = (
                            carrier,
                            first,
                            second,
                        )

    return MappingProxyType(formations)


VALID_STACK_FORMATIONS: Final[Mapping[frozenset[PieceType], tuple[PieceType, ...]]] = (
    _build_valid_formations()
)


class ExtractedPieces(NamedTuple):
    extracted: Piece
    remaining: Piece | None


@overload
def clone_piece(piece: Piece) -> Piece: ...


@overload
def clone_piece(piece: None) -> None: ...


def clone_piece(piece: Piece | None) -> Piece | None:
    if piece is None:
        return None
    return Piece(
        color=piece.color,
        type=piece.type,
        carrying=[clone_piece(child) for child in piece.carrying],
        heroic=piece.heroic,
    )


def flatten_piece(piece: Piece) -> list[Piece]:
    base = Piece(color=piece.color, type=piece.type, heroic=piece.heroic)
    if not piece.carrying:
        return [base]
    result = [base]
    for carried in piece.carrying:
        result.extend(flatten_piece(carried))
    return result


def has_commander(piece: Piece) -> bool:
    return any(part.type is PieceType.COMMANDER for part in flatten_piece(piece))


def _assemble_stack(pieces: Sequence[Piece]) -> Piece | None:
    by_type: dict[PieceType, Piece] = {}
    for part in pieces:
        if part.type in by_type:
            return None
        by_type[part.type] = part

    formation = VALID_STACK_FORMATIONS.get(frozenset(by_type))
    if formation is None:
        return None

    carrier = by_type[formation[0]]
    carried = [by_type[piece_type] for piece_type in formation[1:]]
    return Piece(
        color=carrier.color,
        type=carrier.type,
        carrying=carried,
        heroic=carrier.heroic,
    )


def combine_pieces(pieces: Sequence[Piece]) -> Piece | None:
    if not pieces:
        return None

    flat: list[Piece] = []
    for piece in pieces:
        flat.extend(flatten_piece(piece))

    color = flat[0].color
    if any(part.color is not color for part in flat):
        return None

    return _assemble_stack(flat)


def remove_piece_from_stack(stack: Piece, piece_to_remove: Piece) -> Piece | None:
    types_to_remove = {part.type for part in flatten_piece(piece_to_remove)}

    if not stack.carrying:
        return None if stack.type in types_to_remove else clone_piece(stack)

    remaining = [part for part in flatten_piece(stack) if part.type not in types_to_remove]
    if not remaining:
        return None
    if len(remaining) == 1:
        return remaining[0]

    recombined = _assemble_stack(remaining)
    if recombined is not None:
        return recombined

    carrier, *carried = remaining
    return Piece(
        color=carrier.color,
        type=carrier.type,
        carrying=carried,
        heroic=carrier.heroic,
    )


def extract_pieces(source: Piece, request: Piece) -> ExtractedPieces:
    source_types = {part.type for part in flatten_piece(source)}
    request_parts = flatten_piece(request)

    for req in request_parts:
        if req.type not in source_types:
            raise ValueError(f"Piece {req.type.value} not found in source stack")

    extracted = combine_pieces(request_parts)
    if extracted is None:
        types_desc = ", ".join(part.type.value for part in request_parts)
        raise ValueError(f"Failed to combine extracted pieces: [{types_desc}]")

    remaining = remove_piece_from_stack(source, extracted)
    return ExtractedPieces(extracted=extracted, remaining=remaining)


__all__ = [
    "CARRIER_SLOTS",
    "VALID_STACK_FORMATIONS",
    "ExtractedPieces",
    "clone_piece",
    "combine_pieces",
    "extract_pieces",
    "flatten_piece",
    "has_commander",
    "remove_piece_from_stack",
]
