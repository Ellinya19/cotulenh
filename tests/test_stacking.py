from __future__ import annotations

from itertools import permutations

import pytest

from cotulenh.stacking import (
    CARRIER_SLOTS,
    VALID_STACK_FORMATIONS,
    clone_piece,
    combine_pieces,
    extract_pieces,
    flatten_piece,
    has_commander,
    remove_piece_from_stack,
)
from cotulenh.types import Color, Piece, PieceType
from tests.helpers import make_piece


def test_valid_stack_formations_count_and_uniqueness() -> None:
    # 11 singles + 16 pairs + 7 triples = 34 valid formations
    assert len(VALID_STACK_FORMATIONS) == 34
    assert set(CARRIER_SLOTS) == {
        PieceType.NAVY,
        PieceType.AIR_FORCE,
        PieceType.TANK,
        PieceType.ENGINEER,
        PieceType.HEADQUARTER,
    }


@pytest.mark.parametrize(
    ("types", "expected_order"),
    [
        # Navy 2-piece
        ((PieceType.NAVY, PieceType.AIR_FORCE), (PieceType.NAVY, PieceType.AIR_FORCE)),
        ((PieceType.NAVY, PieceType.COMMANDER), (PieceType.NAVY, PieceType.COMMANDER)),
        ((PieceType.NAVY, PieceType.INFANTRY), (PieceType.NAVY, PieceType.INFANTRY)),
        ((PieceType.NAVY, PieceType.MILITIA), (PieceType.NAVY, PieceType.MILITIA)),
        ((PieceType.NAVY, PieceType.TANK), (PieceType.NAVY, PieceType.TANK)),
        # Air Force 2-piece
        ((PieceType.AIR_FORCE, PieceType.TANK), (PieceType.AIR_FORCE, PieceType.TANK)),
        ((PieceType.AIR_FORCE, PieceType.COMMANDER), (PieceType.AIR_FORCE, PieceType.COMMANDER)),
        ((PieceType.AIR_FORCE, PieceType.INFANTRY), (PieceType.AIR_FORCE, PieceType.INFANTRY)),
        ((PieceType.AIR_FORCE, PieceType.MILITIA), (PieceType.AIR_FORCE, PieceType.MILITIA)),
        # Tank 2-piece
        ((PieceType.TANK, PieceType.COMMANDER), (PieceType.TANK, PieceType.COMMANDER)),
        ((PieceType.TANK, PieceType.INFANTRY), (PieceType.TANK, PieceType.INFANTRY)),
        ((PieceType.TANK, PieceType.MILITIA), (PieceType.TANK, PieceType.MILITIA)),
        # Engineer 2-piece
        ((PieceType.ENGINEER, PieceType.ARTILLERY), (PieceType.ENGINEER, PieceType.ARTILLERY)),
        ((PieceType.ENGINEER, PieceType.ANTI_AIR), (PieceType.ENGINEER, PieceType.ANTI_AIR)),
        ((PieceType.ENGINEER, PieceType.MISSILE), (PieceType.ENGINEER, PieceType.MISSILE)),
        # Headquarter 2-piece
        (
            (PieceType.HEADQUARTER, PieceType.COMMANDER),
            (PieceType.HEADQUARTER, PieceType.COMMANDER),
        ),
        # Navy 3-piece
        (
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.COMMANDER),
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.COMMANDER),
        ),
        (
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.INFANTRY),
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.INFANTRY),
        ),
        (
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.MILITIA),
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.MILITIA),
        ),
        (
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.TANK),
            (PieceType.NAVY, PieceType.AIR_FORCE, PieceType.TANK),
        ),
        # Air Force 3-piece
        (
            (PieceType.AIR_FORCE, PieceType.TANK, PieceType.COMMANDER),
            (PieceType.AIR_FORCE, PieceType.TANK, PieceType.COMMANDER),
        ),
        (
            (PieceType.AIR_FORCE, PieceType.TANK, PieceType.INFANTRY),
            (PieceType.AIR_FORCE, PieceType.TANK, PieceType.INFANTRY),
        ),
        (
            (PieceType.AIR_FORCE, PieceType.TANK, PieceType.MILITIA),
            (PieceType.AIR_FORCE, PieceType.TANK, PieceType.MILITIA),
        ),
    ],
)
def test_combine_all_valid_formations_order_independent(
    types: tuple[PieceType, ...],
    expected_order: tuple[PieceType, ...],
) -> None:
    for perm in permutations(types):
        pieces = [make_piece(pt, Color.RED) for pt in perm]
        combined = combine_pieces(pieces)
        assert combined is not None
        assert combined.type is expected_order[0]
        assert tuple(child.type for child in combined.carrying) == expected_order[1:]


def test_combine_single_piece_and_empty() -> None:
    assert combine_pieces([]) is None

    original = make_piece(PieceType.INFANTRY, Color.BLUE, heroic=True)
    combined = combine_pieces([original])
    assert combined == original
    assert combined is not original


@pytest.mark.parametrize(
    "pieces",
    [
        # Mismatched colors
        [Piece(Color.RED, PieceType.TANK), Piece(Color.BLUE, PieceType.INFANTRY)],
        # Duplicate types
        [Piece(Color.RED, PieceType.TANK), Piece(Color.RED, PieceType.TANK)],
        # Non-carriers
        [Piece(Color.RED, PieceType.INFANTRY), Piece(Color.RED, PieceType.MILITIA)],
        [Piece(Color.RED, PieceType.ARTILLERY), Piece(Color.RED, PieceType.INFANTRY)],
        # Invalid carrier-passenger pairs
        [Piece(Color.RED, PieceType.TANK), Piece(Color.RED, PieceType.ARTILLERY)],
        [Piece(Color.RED, PieceType.ENGINEER), Piece(Color.RED, PieceType.INFANTRY)],
        [Piece(Color.RED, PieceType.HEADQUARTER), Piece(Color.RED, PieceType.INFANTRY)],
        [Piece(Color.RED, PieceType.NAVY), Piece(Color.RED, PieceType.ENGINEER)],
        # Slot collision (both in Navy slot 2)
        [
            Piece(Color.RED, PieceType.NAVY),
            Piece(Color.RED, PieceType.TANK),
            Piece(Color.RED, PieceType.INFANTRY),
        ],
        # Slot collision (both in Air Force slot 2)
        [
            Piece(Color.RED, PieceType.AIR_FORCE),
            Piece(Color.RED, PieceType.INFANTRY),
            Piece(Color.RED, PieceType.MILITIA),
        ],
        # Four pieces exceed max stack slots
        [
            Piece(Color.RED, PieceType.NAVY),
            Piece(Color.RED, PieceType.AIR_FORCE),
            Piece(Color.RED, PieceType.TANK),
            Piece(Color.RED, PieceType.INFANTRY),
        ],
    ],
)
def test_combine_invalid_combinations_return_none(pieces: list[Piece]) -> None:
    assert combine_pieces(pieces) is None


def test_combine_rejects_nested_color_mismatch() -> None:
    bad_nested = Piece(
        color=Color.RED,
        type=PieceType.TANK,
        carrying=[Piece(color=Color.BLUE, type=PieceType.INFANTRY)],
    )
    assert combine_pieces([bad_nested]) is None


def test_combine_adds_to_existing_stack_and_preserves_heroic() -> None:
    air_militia = make_piece(
        PieceType.AIR_FORCE,
        Color.RED,
        heroic=True,
        carrying=[make_piece(PieceType.MILITIA, Color.RED)],
    )
    tank = make_piece(PieceType.TANK, Color.RED, heroic=True)

    combined = combine_pieces([air_militia, tank])
    assert combined is not None
    assert combined.type is PieceType.AIR_FORCE
    assert combined.heroic is True
    assert [(p.type, p.heroic) for p in combined.carrying] == [
        (PieceType.TANK, True),
        (PieceType.MILITIA, False),
    ]
    # Caller inputs remain unchanged
    assert len(air_militia.carrying) == 1
    assert air_militia.carrying[0].type is PieceType.MILITIA


def test_remove_piece_from_single_piece() -> None:
    tank = make_piece(PieceType.TANK, Color.RED)
    assert remove_piece_from_stack(tank, make_piece(PieceType.TANK, Color.RED)) is None

    unchanged = remove_piece_from_stack(tank, make_piece(PieceType.INFANTRY, Color.RED))
    assert unchanged == tank
    assert unchanged is not tank


def test_remove_piece_from_two_piece_stack() -> None:
    stack = make_piece(
        PieceType.TANK,
        Color.RED,
        heroic=True,
        carrying=[make_piece(PieceType.INFANTRY, Color.RED)],
    )

    rem_passenger = remove_piece_from_stack(stack, make_piece(PieceType.INFANTRY, Color.RED))
    assert rem_passenger == Piece(Color.RED, PieceType.TANK, heroic=True)

    rem_carrier = remove_piece_from_stack(stack, make_piece(PieceType.TANK, Color.RED))
    assert rem_carrier == Piece(Color.RED, PieceType.INFANTRY, heroic=False)

    # Original stack is untouched
    assert len(stack.carrying) == 1


def test_remove_carrier_from_three_piece_stack_promotes_next_carrier() -> None:
    nft = make_piece(
        PieceType.NAVY,
        Color.RED,
        carrying=[
            make_piece(PieceType.AIR_FORCE, Color.RED, heroic=True),
            make_piece(PieceType.TANK, Color.RED),
        ],
    )

    after_navy = remove_piece_from_stack(nft, make_piece(PieceType.NAVY, Color.RED))
    assert after_navy is not None
    assert after_navy.type is PieceType.AIR_FORCE
    assert after_navy.heroic is True
    assert [p.type for p in after_navy.carrying] == [PieceType.TANK]

    after_af_tank = remove_piece_from_stack(
        nft,
        make_piece(
            PieceType.AIR_FORCE,
            Color.RED,
            carrying=[make_piece(PieceType.TANK, Color.RED)],
        ),
    )
    assert after_af_tank == Piece(Color.RED, PieceType.NAVY)

    after_all = remove_piece_from_stack(nft, nft)
    assert after_all is None


def test_remove_from_non_canonical_stack_falls_back_to_first_remaining() -> None:
    non_canonical = Piece(
        color=Color.RED,
        type=PieceType.TANK,
        carrying=[
            Piece(color=Color.RED, type=PieceType.INFANTRY),
            Piece(color=Color.RED, type=PieceType.COMMANDER),
        ],
    )
    rem = remove_piece_from_stack(non_canonical, Piece(Color.RED, PieceType.TANK))
    assert rem is not None
    assert rem.type is PieceType.INFANTRY
    assert [p.type for p in rem.carrying] == [PieceType.COMMANDER]


def test_extract_pieces_success_and_errors() -> None:
    stack = make_piece(
        PieceType.NAVY,
        Color.RED,
        carrying=[
            make_piece(PieceType.AIR_FORCE, Color.RED),
            make_piece(PieceType.TANK, Color.RED),
        ],
    )
    extracted, remaining = extract_pieces(stack, make_piece(PieceType.AIR_FORCE, Color.RED))
    assert extracted == Piece(Color.RED, PieceType.AIR_FORCE)
    assert remaining == Piece(
        Color.RED,
        PieceType.NAVY,
        carrying=[Piece(Color.RED, PieceType.TANK)],
    )

    with pytest.raises(ValueError, match="not found in source stack"):
        extract_pieces(stack, make_piece(PieceType.INFANTRY, Color.RED))

    invalid_request = Piece(
        color=Color.RED,
        type=PieceType.TANK,
        carrying=[Piece(color=Color.RED, type=PieceType.INFANTRY)],
    )
    source_with_all = Piece(
        color=Color.RED,
        type=PieceType.NAVY,
        carrying=[
            Piece(color=Color.RED, type=PieceType.TANK),
            Piece(color=Color.RED, type=PieceType.INFANTRY),
        ],
    )
    # Valid sub-stack (T+I) succeeds
    ext_sub, rem_sub = extract_pieces(source_with_all, invalid_request)
    assert ext_sub.type is PieceType.TANK
    assert rem_sub == Piece(Color.RED, PieceType.NAVY)

    # Uncombinable requested subset raises ValueError
    uncombinable_req = Piece(
        color=Color.RED,
        type=PieceType.NAVY,
        carrying=[
            Piece(color=Color.RED, type=PieceType.TANK),
            Piece(color=Color.RED, type=PieceType.INFANTRY),
        ],
    )
    with pytest.raises(ValueError, match="Failed to combine extracted pieces"):
        extract_pieces(source_with_all, uncombinable_req)


def test_flatten_clone_and_has_commander() -> None:
    nested = Piece(
        color=Color.RED,
        type=PieceType.NAVY,
        carrying=[
            Piece(
                color=Color.RED,
                type=PieceType.AIR_FORCE,
                carrying=[Piece(color=Color.RED, type=PieceType.COMMANDER, heroic=True)],
            )
        ],
    )
    flat = flatten_piece(nested)
    assert [(p.type, p.heroic, p.carrying) for p in flat] == [
        (PieceType.NAVY, False, []),
        (PieceType.AIR_FORCE, False, []),
        (PieceType.COMMANDER, True, []),
    ]
    assert has_commander(nested)
    assert not has_commander(make_piece(PieceType.TANK, Color.RED))

    assert clone_piece(None) is None
    copied = clone_piece(nested)
    assert copied == nested
    assert copied is not nested
    assert copied.carrying is not nested.carrying
    copied.carrying[0].heroic = True
    assert nested.carrying[0].heroic is False
