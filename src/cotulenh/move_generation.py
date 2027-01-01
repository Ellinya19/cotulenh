"""Pseudo-legal move generation for CoTuLenh pieces, terrain, and deploys."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Protocol, TypeAlias

from cotulenh.air_defense import AirDefenseResult, get_check_air_defense_zone
from cotulenh.notation import add_move
from cotulenh.stacking import combine_pieces, flatten_piece
from cotulenh.types import (
    BOARD_FILES,
    HEAVY_PIECES,
    MIXED_FILE_INDEX,
    SQUARE_MAP,
    VALID_SQUARES,
    AirDefense,
    Color,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    algebraic,
    file,
    get_movement_mask,
    is_square_on_board,
    rank,
    swap_color,
)

OFFSET_NORTH: Final[int] = -16
OFFSET_EAST: Final[int] = 1
OFFSET_SOUTH: Final[int] = 16
OFFSET_WEST: Final[int] = -1
OFFSET_NE: Final[int] = -15
OFFSET_NW: Final[int] = -17
OFFSET_SE: Final[int] = 17
OFFSET_SW: Final[int] = 15

ORTHOGONAL_OFFSETS: Final[tuple[int, ...]] = (
    OFFSET_NORTH,
    OFFSET_EAST,
    OFFSET_SOUTH,
    OFFSET_WEST,
)
DIAGONAL_OFFSETS: Final[tuple[int, ...]] = (
    OFFSET_NW,
    OFFSET_NE,
    OFFSET_SE,
    OFFSET_SW,
)
ALL_OFFSETS: Final[tuple[int, ...]] = (*ORTHOGONAL_OFFSETS, *DIAGONAL_OFFSETS)
_ORTHOGONAL_SET: Final[frozenset[int]] = frozenset(ORTHOGONAL_OFFSETS)

_COMMANDER_MAX_RANGE: Final[int] = BOARD_FILES
_UPPER_HALF_MAX_RANK: Final[int] = 5
_BRIDGE_FILE_F: Final[int] = 5
_BRIDGE_FILE_H: Final[int] = 7

# Coastal diagonal corners that block Navy diagonal movement.
_NAVY_DIAGONAL_BLOCKS: Final[Mapping[int, frozenset[int]]] = MappingProxyType(
    {
        OFFSET_NE: frozenset({SQUARE_MAP["d6"]}),
        OFFSET_SW: frozenset({SQUARE_MAP["c5"]}),
        OFFSET_NW: frozenset({SQUARE_MAP["c8"]}),
        OFFSET_SE: frozenset({SQUARE_MAP["d7"]}),
    }
)

CommanderConstraints: TypeAlias = set[int]


def get_opposite_offset(offset: int) -> int:
    return -offset


@dataclass(frozen=True, slots=True)
class PieceSpecialRules:
    commander_adjacent_capture_only: bool = False
    navy_attack_mechanisms: bool = False
    missile_special_range: bool = False


@dataclass(frozen=True, slots=True)
class PieceMovementConfig:
    move_range: float
    capture_range: int
    can_move_diagonal: bool
    capture_ignores_piece_blocking: bool
    move_ignores_blocking: bool
    special_rules: PieceSpecialRules = PieceSpecialRules()


BASE_MOVEMENT_CONFIG: Final[Mapping[PieceType, PieceMovementConfig]] = MappingProxyType(
    {
        PieceType.COMMANDER: PieceMovementConfig(
            move_range=math.inf,
            capture_range=1,
            can_move_diagonal=False,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
            special_rules=PieceSpecialRules(commander_adjacent_capture_only=True),
        ),
        PieceType.INFANTRY: PieceMovementConfig(
            move_range=1,
            capture_range=1,
            can_move_diagonal=False,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
        ),
        PieceType.ENGINEER: PieceMovementConfig(
            move_range=1,
            capture_range=1,
            can_move_diagonal=False,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
        ),
        PieceType.TANK: PieceMovementConfig(
            move_range=2,
            capture_range=2,
            can_move_diagonal=False,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
        ),
        PieceType.MILITIA: PieceMovementConfig(
            move_range=1,
            capture_range=1,
            can_move_diagonal=True,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
        ),
        PieceType.ARTILLERY: PieceMovementConfig(
            move_range=3,
            capture_range=3,
            can_move_diagonal=True,
            capture_ignores_piece_blocking=True,
            move_ignores_blocking=False,
        ),
        PieceType.ANTI_AIR: PieceMovementConfig(
            move_range=1,
            capture_range=1,
            can_move_diagonal=False,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
        ),
        PieceType.MISSILE: PieceMovementConfig(
            move_range=2,
            capture_range=2,
            can_move_diagonal=True,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
            special_rules=PieceSpecialRules(missile_special_range=True),
        ),
        PieceType.AIR_FORCE: PieceMovementConfig(
            move_range=4,
            capture_range=4,
            can_move_diagonal=True,
            capture_ignores_piece_blocking=True,
            move_ignores_blocking=True,
        ),
        PieceType.NAVY: PieceMovementConfig(
            move_range=4,
            capture_range=4,
            can_move_diagonal=True,
            capture_ignores_piece_blocking=True,
            move_ignores_blocking=False,
            special_rules=PieceSpecialRules(navy_attack_mechanisms=True),
        ),
        PieceType.HEADQUARTER: PieceMovementConfig(
            move_range=0,
            capture_range=0,
            can_move_diagonal=False,
            capture_ignores_piece_blocking=False,
            move_ignores_blocking=False,
        ),
    }
)


def get_piece_movement_config(piece_type: PieceType, is_hero: bool) -> PieceMovementConfig:
    base = BASE_MOVEMENT_CONFIG[piece_type]
    if not is_hero:
        return base

    if piece_type is PieceType.HEADQUARTER:
        move_range: float = 2
        capture_range = 2
    else:
        move_range = math.inf if math.isinf(base.move_range) else base.move_range + 1
        capture_range = base.capture_range + 1

    return PieceMovementConfig(
        move_range=move_range,
        capture_range=capture_range,
        can_move_diagonal=True,
        capture_ignores_piece_blocking=base.capture_ignores_piece_blocking,
        move_ignores_blocking=base.move_ignores_blocking,
        special_rules=base.special_rules,
    )


class DeploySessionProtocol(Protocol):
    @property
    def stack_square(self) -> int: ...

    @property
    def original_piece(self) -> Piece: ...

    @property
    def remaining(self) -> list[Piece]: ...

    def generate_recombine_moves(
        self, filter_piece: PieceType | None = None
    ) -> list[InternalMove]: ...


class MoveGenGameProtocol(Protocol):
    def get(self, square: Square | int) -> Piece | None: ...

    def turn(self) -> Color: ...

    def get_commander_square(self, color: Color) -> int: ...

    def get_air_defense(self) -> AirDefense: ...

    def get_session(self) -> DeploySessionProtocol | None: ...


def get_commander_exposure_constraints(
    game: MoveGenGameProtocol,
    us_commander_sq: int,
    them_commander_sq: int,
) -> CommanderConstraints | None:
    if them_commander_sq == -1:
        return None
    them_piece = game.get(them_commander_sq)
    if them_piece is None or them_piece.type is not PieceType.COMMANDER:
        return None

    us_rank = rank(us_commander_sq)
    us_file = file(us_commander_sq)
    them_rank = rank(them_commander_sq)
    them_file = file(them_commander_sq)

    constraints: CommanderConstraints = set()

    v_offset = OFFSET_NORTH if us_rank < them_rank else OFFSET_SOUTH

    if us_file < them_file:
        h_offset = OFFSET_WEST
    elif us_file > them_file:
        h_offset = OFFSET_EAST
    else:
        h_offset = 0

    rays: list[int] = [v_offset]
    if h_offset != 0:
        rays.append(h_offset)

    for offset in rays:
        sq = them_commander_sq + offset
        while is_square_on_board(sq):
            if sq == us_commander_sq:
                constraints.add(sq)
            else:
                if game.get(sq) is not None:
                    break
                constraints.add(sq)
            sq += offset

    return constraints


def _can_commander_capture_enemy_commander(
    is_commander: bool,
    target_piece: Piece,
    them: Color,
    is_orthogonal: bool,
) -> bool:
    return (
        is_commander
        and target_piece.type is PieceType.COMMANDER
        and target_piece.color is them
        and is_orthogonal
    )


def _can_commander_capture_at(current_range: int, capture_range: int) -> bool:
    return current_range <= capture_range


def _should_block_commander_slide(
    game: MoveGenGameProtocol,
    to_sq: int,
    offset: int,
    them: Color,
    is_commander: bool,
    is_orthogonal: bool,
) -> bool:
    if not is_commander or not is_orthogonal:
        return False

    look_ahead = to_sq + offset
    while is_square_on_board(look_ahead):
        piece = game.get(look_ahead)
        if piece is not None:
            return piece.type is PieceType.COMMANDER and piece.color is them
        look_ahead += offset
    return False


def _is_piece_blocking(
    target_piece: Piece,
    piece_type: PieceType,
    us: Color,
    move_ignores_blocking: bool,
) -> bool:
    if move_ignores_blocking:
        return False
    return not (piece_type is PieceType.NAVY and target_piece.color is us)


def _should_stop_ray_at_piece(
    target_piece: Piece,
    piece_type: PieceType,
    them: Color,
    is_orthogonal: bool,
    piece_blocked_movement: bool,
    capture_ignores_piece_blocking: bool,
    move_ignores_blocking: bool,
) -> bool:
    if piece_type is PieceType.COMMANDER:
        can_capture_enemy_cmd = (
            target_piece.type is PieceType.COMMANDER
            and target_piece.color is them
            and is_orthogonal
        )
        return not can_capture_enemy_cmd

    return (
        piece_blocked_movement
        and not capture_ignores_piece_blocking
        and not move_ignores_blocking
    )


def _is_range_exceeded(
    current_range: int,
    piece_type: PieceType,
    is_diagonal: bool,
    move_range: float,
    capture_range: int,
) -> bool:
    if piece_type is PieceType.MISSILE and is_diagonal and current_range > move_range - 1:
        return True
    if piece_type is not PieceType.COMMANDER:
        return current_range > move_range and current_range > capture_range
    return current_range > _COMMANDER_MAX_RANGE


def _is_navy_blocked_diagonal(offset: int, to_sq: int) -> bool:
    blocked = _NAVY_DIAGONAL_BLOCKS.get(offset)
    return blocked is not None and to_sq in blocked


def _is_heavy_piece_crossing_blocked(from_sq: int, to_sq: int, offset: int) -> bool:
    from_file = file(from_sq)
    from_rank = rank(from_sq)
    to_file = file(to_sq)
    to_rank = rank(to_sq)
    is_vertical_offset = offset in (OFFSET_SOUTH, OFFSET_NORTH)

    zone_from = (
        0 if from_file < MIXED_FILE_INDEX else (1 if from_rank <= _UPPER_HALF_MAX_RANK else 2)
    )
    zone_to = 0 if to_file < MIXED_FILE_INDEX else (1 if to_rank <= _UPPER_HALF_MAX_RANK else 2)

    if zone_from != 0 and zone_to != 0 and zone_from != zone_to:
        is_bridge_cross = is_vertical_offset and (
            from_file == _BRIDGE_FILE_F or to_file == _BRIDGE_FILE_H
        )
        return not is_bridge_cross
    return False


def _check_terrain_blocking(
    from_sq: int,
    to_sq: int,
    piece_type: PieceType,
    offset: int,
) -> bool:
    if not get_movement_mask(piece_type)[to_sq]:
        return piece_type is not PieceType.AIR_FORCE
    if piece_type in HEAVY_PIECES and _is_heavy_piece_crossing_blocked(from_sq, to_sq, offset):
        return True
    return piece_type is PieceType.NAVY and _is_navy_blocked_diagonal(offset, to_sq)


def _can_navy_capture_at(current_range: int, target_type: PieceType, capture_range: int) -> bool:
    if target_type is PieceType.NAVY:
        return current_range <= capture_range
    return current_range <= capture_range - 1


def _determine_capture_options(
    piece_type: PieceType,
    target_piece: Piece,
    to_sq: int,
    stay_mask: bytes,
    is_deploy_move: bool,
    terrain_blocked_movement: bool = False,
) -> tuple[bool, bool]:
    if not stay_mask[to_sq] or (piece_type is PieceType.NAVY and terrain_blocked_movement):
        return False, True
    if piece_type is PieceType.AIR_FORCE and not is_deploy_move:
        if target_piece.type is PieceType.AIR_FORCE:
            return True, False
        return True, True
    return True, False


def _handle_capture_logic(
    moves: list[InternalMove],
    from_sq: int,
    to_sq: int,
    piece_data: Piece,
    target_piece: Piece,
    current_range: int,
    config: PieceMovementConfig,
    is_deploy_move: bool,
    is_suicide_move: bool,
    is_commander: bool,
    is_navy: bool,
    stay_mask: bytes,
    terrain_blocked_movement: bool = False,
) -> None:
    us = piece_data.color

    if is_suicide_move:
        add_move(moves, us, from_sq, to_sq, piece_data, target_piece, MoveFlag.SUICIDE_CAPTURE)
        return

    if is_commander and not _can_commander_capture_at(current_range, config.capture_range):
        return
    if is_navy and not _can_navy_capture_at(current_range, target_piece.type, config.capture_range):
        return

    add_normal, add_stay = _determine_capture_options(
        piece_data.type,
        target_piece,
        to_sq,
        stay_mask,
        is_deploy_move,
        terrain_blocked_movement,
    )
    if add_normal:
        add_move(moves, us, from_sq, to_sq, piece_data, target_piece, MoveFlag.CAPTURE)
    if add_stay:
        add_move(moves, us, from_sq, to_sq, piece_data, target_piece, MoveFlag.STAY_CAPTURE)


def generate_moves_in_direction(
    game: MoveGenGameProtocol,
    moves: list[InternalMove],
    from_sq: int,
    piece_data: Piece,
    config: PieceMovementConfig,
    offset: int,
    is_deploy_move: bool,
    them: Color,
    constraints: CommanderConstraints | None = None,
) -> None:
    us = piece_data.color
    piece_type = piece_data.type

    is_commander = piece_type is PieceType.COMMANDER
    is_air_force = piece_type is PieceType.AIR_FORCE
    is_navy = piece_type is PieceType.NAVY

    is_orthogonal = offset in _ORTHOGONAL_SET
    is_diagonal = not is_orthogonal
    move_range = config.move_range
    capture_range = config.capture_range
    move_ignores_blocking = config.move_ignores_blocking
    capture_ignores_piece_blocking = config.capture_ignores_piece_blocking

    stay_mask = get_movement_mask(piece_type)
    check_air_force_state = (
        get_check_air_defense_zone(game, from_sq, them, offset, piece_data.heroic)
        if is_air_force
        else None
    )

    current_range = 0
    to_sq = from_sq
    piece_blocked_movement = False
    terrain_blocked_movement = False

    while True:
        to_sq += offset
        current_range += 1

        if not is_square_on_board(to_sq):
            break

        if is_commander and constraints is not None and to_sq in constraints:
            break

        air_defense_result: AirDefenseResult | None = None
        if check_air_force_state is not None:
            air_defense_result = check_air_force_state()
            if air_defense_result is AirDefenseResult.DESTROYED:
                break

        if _is_range_exceeded(current_range, piece_type, is_diagonal, move_range, capture_range):
            break

        target_piece = game.get(to_sq)

        if not terrain_blocked_movement:
            terrain_blocked_movement = _check_terrain_blocking(from_sq, to_sq, piece_type, offset)

        if target_piece is not None:
            target_color = target_piece.color

            if _can_commander_capture_enemy_commander(
                is_commander, target_piece, them, is_orthogonal
            ):
                add_move(moves, us, from_sq, to_sq, piece_data, target_piece, MoveFlag.CAPTURE)
                break

            if (
                target_color is them
                and current_range <= capture_range
                and not (is_commander and target_piece.type is PieceType.COMMANDER)
            ):
                _handle_capture_logic(
                    moves,
                    from_sq,
                    to_sq,
                    piece_data,
                    target_piece,
                    current_range,
                    config,
                    is_deploy_move,
                    air_defense_result is AirDefenseResult.KAMIKAZE,
                    is_commander,
                    is_navy,
                    stay_mask,
                    terrain_blocked_movement,
                )

            if target_color is us:
                combined_piece = combine_pieces([piece_data, target_piece])
                if combined_piece is not None and combined_piece.carrying:
                    combined_mask = get_movement_mask(combined_piece.type)
                    can_board_navy_over_sea = (
                        is_commander
                        and target_piece.type is PieceType.NAVY
                        and combined_piece.type is PieceType.NAVY
                    )
                    if (
                        current_range <= move_range
                        and (not terrain_blocked_movement or can_board_navy_over_sea)
                        and not piece_blocked_movement
                        and combined_mask[to_sq]
                    ):
                        add_move(
                            moves,
                            us,
                            from_sq,
                            to_sq,
                            piece_data,
                            target_piece,
                            MoveFlag.COMBINATION,
                        )

            if _is_piece_blocking(target_piece, piece_type, us, move_ignores_blocking):
                piece_blocked_movement = True

            if _should_stop_ray_at_piece(
                target_piece,
                piece_type,
                them,
                is_orthogonal,
                piece_blocked_movement,
                capture_ignores_piece_blocking,
                move_ignores_blocking,
            ):
                break
        else:
            can_move = (
                current_range <= move_range
                and not terrain_blocked_movement
                and not piece_blocked_movement
                and bool(stay_mask[to_sq])
                and (not is_air_force or air_defense_result is AirDefenseResult.SAFE_PASS)
            )
            if can_move and not _should_block_commander_slide(
                game, to_sq, offset, them, is_commander, is_orthogonal
            ):
                add_move(moves, us, from_sq, to_sq, piece_data)


def generate_moves_for_piece(
    game: MoveGenGameProtocol,
    from_sq: int,
    piece_data: Piece,
    is_deploy_move: bool = False,
) -> list[InternalMove]:
    moves: list[InternalMove] = []
    us = piece_data.color
    them = swap_color(us)
    config = get_piece_movement_config(piece_data.type, piece_data.heroic)
    offsets = ALL_OFFSETS if config.can_move_diagonal else ORTHOGONAL_OFFSETS

    exposure_constraints: CommanderConstraints | None = None
    if piece_data.type is PieceType.COMMANDER:
        them_commander_sq = game.get_commander_square(them)
        exposure_constraints = get_commander_exposure_constraints(game, from_sq, them_commander_sq)

    for offset in offsets:
        generate_moves_in_direction(
            game,
            moves,
            from_sq,
            piece_data,
            config,
            offset,
            is_deploy_move,
            them,
            exposure_constraints,
        )

    return moves


def _generate_deploy_moves_for_pieces(
    game: MoveGenGameProtocol,
    from_square: int,
    pieces: Sequence[Piece],
    filter_piece: PieceType | None = None,
) -> list[InternalMove]:
    moves: list[InternalMove] = []
    for piece in pieces:
        if filter_piece is not None and piece.type is not filter_piece:
            continue
        piece_moves = generate_moves_for_piece(game, from_square, piece, is_deploy_move=True)
        for move in piece_moves:
            move.flags |= MoveFlag.DEPLOY
            moves.append(move)
    return moves


def generate_deploy_moves(
    game: MoveGenGameProtocol,
    stack_square: int,
    filter_piece: PieceType | None = None,
    session: DeploySessionProtocol | None = None,
) -> list[InternalMove]:
    us = game.turn()
    deploy_session = session if session is not None else game.get_session()

    carrier_piece = (
        deploy_session.original_piece if deploy_session is not None else game.get(stack_square)
    )
    if carrier_piece is None or carrier_piece.color is not us:
        return []

    if not carrier_piece.carrying and (
        deploy_session is None or deploy_session.stack_square != stack_square
    ):
        return []

    candidates = (
        deploy_session.remaining if deploy_session is not None else flatten_piece(carrier_piece)
    )
    moves = _generate_deploy_moves_for_pieces(game, stack_square, candidates, filter_piece)

    if deploy_session is not None:
        recombine_moves = deploy_session.generate_recombine_moves(filter_piece)
        recombine_by_key: dict[tuple[PieceType, int], InternalMove] = {
            (m.piece.type, m.to_square): m for m in recombine_moves
        }

        for idx, move in enumerate(moves):
            key = (move.piece.type, move.to_square)
            replacement = recombine_by_key.pop(key, None)
            if replacement is not None:
                moves[idx] = replacement

        moves.extend(recombine_by_key.values())

    return moves


def _generate_moves_from_square(
    game: MoveGenGameProtocol,
    sq: int,
    moves: list[InternalMove],
    filter_piece: PieceType | None = None,
) -> None:
    us = game.turn()
    piece_data = game.get(sq)
    if piece_data is None or piece_data.color is not us:
        return

    if piece_data.carrying:
        candidates = flatten_piece(piece_data)
        moves.extend(_generate_deploy_moves_for_pieces(game, sq, candidates, filter_piece))

    if filter_piece is None or piece_data.type is filter_piece:
        moves.extend(generate_moves_for_piece(game, sq, piece_data, is_deploy_move=False))


def generate_normal_moves(
    game: MoveGenGameProtocol,
    filter_piece: PieceType | None = None,
    filter_square: Square | None = None,
) -> list[InternalMove]:
    us = game.turn()
    moves: list[InternalMove] = []

    if filter_square is not None:
        sq = SQUARE_MAP.get(filter_square)
        if sq is None:
            return []
        piece = game.get(sq)
        if piece is None or piece.color is not us:
            return []
        _generate_moves_from_square(game, sq, moves, filter_piece)
        return moves

    for from_sq in VALID_SQUARES:
        _generate_moves_from_square(game, from_sq, moves, filter_piece)
    return moves


def generate_moves(
    game: MoveGenGameProtocol,
    filter_square: Square | int | None = None,
    filter_piece: PieceType | None = None,
) -> list[InternalMove]:
    session = game.get_session()
    if session is not None:
        return generate_deploy_moves(game, session.stack_square, filter_piece, session)

    square_to_filter: Square | None
    if isinstance(filter_square, int):
        if not is_square_on_board(filter_square):
            return []
        square_to_filter = algebraic(filter_square)
    else:
        square_to_filter = filter_square

    return generate_normal_moves(game, filter_piece, square_to_filter)


__all__ = [
    "ALL_OFFSETS",
    "BASE_MOVEMENT_CONFIG",
    "DIAGONAL_OFFSETS",
    "OFFSET_EAST",
    "OFFSET_NE",
    "OFFSET_NORTH",
    "OFFSET_NW",
    "OFFSET_SE",
    "OFFSET_SOUTH",
    "OFFSET_SW",
    "OFFSET_WEST",
    "ORTHOGONAL_OFFSETS",
    "CommanderConstraints",
    "DeploySessionProtocol",
    "MoveGenGameProtocol",
    "PieceMovementConfig",
    "PieceSpecialRules",
    "generate_deploy_moves",
    "generate_moves",
    "generate_moves_for_piece",
    "generate_moves_in_direction",
    "generate_normal_moves",
    "get_commander_exposure_constraints",
    "get_opposite_offset",
    "get_piece_movement_config",
]
