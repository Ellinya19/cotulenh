from __future__ import annotations

import math

from cotulenh.air_defense import update_air_defense
from cotulenh.move_generation import (
    ALL_OFFSETS,
    DIAGONAL_OFFSETS,
    OFFSET_NORTH,
    OFFSET_SOUTH,
    ORTHOGONAL_OFFSETS,
    DeploySessionProtocol,
    generate_deploy_moves,
    generate_moves,
    generate_moves_for_piece,
    get_commander_exposure_constraints,
    get_opposite_offset,
    get_piece_movement_config,
)
from cotulenh.stacking import has_commander
from cotulenh.types import (
    SQUARE_MAP,
    AirDefense,
    Color,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    algebraic,
    parse_square,
)
from tests.helpers import make_move, make_piece


class _StubGame:
    def __init__(
        self,
        pieces: dict[Square, Piece] | None = None,
        turn: Color = Color.RED,
        session: DeploySessionProtocol | None = None,
    ) -> None:
        self._pieces: dict[int, Piece] = {}
        self._turn = turn
        self._session = session
        self._commanders: dict[Color, int] = {Color.RED: -1, Color.BLUE: -1}
        for sq, piece in (pieces or {}).items():
            self.put(piece, sq)
        self._air_defense: AirDefense = update_air_defense(self)

    def put(self, piece: Piece, square: Square) -> None:
        idx = SQUARE_MAP[square]
        self._pieces[idx] = piece
        if has_commander(piece):
            self._commanders[piece.color] = idx
        self._air_defense = update_air_defense(self)

    def get(self, square: Square | int) -> Piece | None:
        return self._pieces.get(parse_square(square))

    def turn(self) -> Color:
        return self._turn

    def get_commander_square(self, color: Color) -> int:
        return self._commanders[color]

    def get_air_defense(self) -> AirDefense:
        return self._air_defense

    def get_session(self) -> DeploySessionProtocol | None:
        return self._session


class _StubSession:
    def __init__(
        self,
        stack_square: int,
        original_piece: Piece,
        remaining: list[Piece],
        recombine_moves: list[InternalMove] | None = None,
    ) -> None:
        self._stack_square = stack_square
        self._original_piece = original_piece
        self._remaining = remaining
        self._recombine_moves = recombine_moves or []

    @property
    def stack_square(self) -> int:
        return self._stack_square

    @property
    def original_piece(self) -> Piece:
        return self._original_piece

    @property
    def remaining(self) -> list[Piece]:
        return self._remaining

    def generate_recombine_moves(
        self, filter_piece: PieceType | None = None
    ) -> list[InternalMove]:
        if filter_piece is None:
            return list(self._recombine_moves)
        return [m for m in self._recombine_moves if m.piece.type is filter_piece]


def _dests(moves: list[InternalMove]) -> set[Square]:
    return {algebraic(m.to_square) for m in moves}


def test_offsets_and_movement_configs() -> None:
    assert len(ORTHOGONAL_OFFSETS) == 4
    assert len(DIAGONAL_OFFSETS) == 4
    assert len(ALL_OFFSETS) == 8
    assert get_opposite_offset(OFFSET_NORTH) == OFFSET_SOUTH

    cmd = get_piece_movement_config(PieceType.COMMANDER, False)
    assert math.isinf(cmd.move_range)
    assert cmd.capture_range == 1
    assert not cmd.can_move_diagonal

    hero_cmd = get_piece_movement_config(PieceType.COMMANDER, True)
    assert math.isinf(hero_cmd.move_range)
    assert hero_cmd.capture_range == 2
    assert hero_cmd.can_move_diagonal

    hq = get_piece_movement_config(PieceType.HEADQUARTER, False)
    assert hq.move_range == 0 and hq.capture_range == 0 and not hq.can_move_diagonal

    hero_hq = get_piece_movement_config(PieceType.HEADQUARTER, True)
    assert hero_hq.move_range == 2 and hero_hq.capture_range == 2 and hero_hq.can_move_diagonal

    hero_inf = get_piece_movement_config(PieceType.INFANTRY, True)
    assert hero_inf.move_range == 2 and hero_inf.capture_range == 2 and hero_inf.can_move_diagonal


def test_infantry_militia_tank_and_hq_movement() -> None:
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "e4": make_piece(PieceType.INFANTRY, Color.RED),
        }
    )
    assert _dests(generate_moves(game, filter_square="e4")) == {"e5", "e3", "d4", "f4"}

    # Militia moves 1 square in all 8 directions
    game.put(make_piece(PieceType.MILITIA, Color.RED), "g4")
    assert _dests(generate_moves(game, filter_square="g4")) == {
        "f5",
        "g5",
        "h5",
        "f4",
        "h4",
        "f3",
        "g3",
        "h3",
    }

    # Regular HQ cannot move; Heroic HQ moves 1-2 squares in all 8 directions
    game.put(make_piece(PieceType.HEADQUARTER, Color.RED), "i3")
    assert generate_moves(game, filter_square="i3") == []
    game.put(make_piece(PieceType.HEADQUARTER, Color.RED, heroic=True), "i3")
    hero_hq_dests = _dests(generate_moves(game, filter_square="i3"))
    assert {
        "i4",
        "i5",
        "i2",
        "i1",
        "h3",
        "g3",
        "j3",
        "k3",
        "h4",
        "g5",
        "j4",
        "k5",
        "h2",
        "g1",
        "j2",
        "k1",
    } == hero_hq_dests

    # Tank moves up to 2 squares orthogonally and stops at blocking piece
    game.put(make_piece(PieceType.TANK, Color.RED), "e8")
    game.put(make_piece(PieceType.INFANTRY, Color.BLUE), "e9")
    tank_moves = generate_moves(game, filter_square="e8")
    assert "e9" in _dests(tank_moves)
    assert "e10" not in _dests(tank_moves)


def test_heavy_piece_river_and_bridge_rules() -> None:
    # Artillery at e5 cannot cross river to e7/e8 (not on bridge file f or h)
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "e5": make_piece(PieceType.ARTILLERY, Color.RED),
            "f5": make_piece(PieceType.ARTILLERY, Color.RED),
            "h5": make_piece(PieceType.ARTILLERY, Color.RED),
        }
    )
    e5_dests = _dests(generate_moves(game, filter_square="e5"))
    assert "e6" in e5_dests
    assert "e7" not in e5_dests
    assert "e8" not in e5_dests

    # Artillery at f5 and h5 CAN cross river vertically along bridge files f and h
    f5_dests = _dests(generate_moves(game, filter_square="f5"))
    assert {"f6", "f7", "f8"} <= f5_dests
    assert "g7" not in f5_dests  # Diagonal across river is still blocked

    h5_dests = _dests(generate_moves(game, filter_square="h5"))
    assert {"h6", "h7", "h8"} <= h5_dests


def test_missile_diagonal_range_limit() -> None:
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "g3": make_piece(PieceType.MISSILE, Color.RED),
        }
    )
    normal_dests = _dests(generate_moves(game, filter_square="g3"))
    # Orthogonal range 2, diagonal range 1
    assert {"g5", "e3", "i3", "f4", "h4"} <= normal_dests
    assert "e5" not in normal_dests
    assert "i5" not in normal_dests

    # Heroic Missile: orthogonal range 3, diagonal range 2
    game.put(make_piece(PieceType.MISSILE, Color.RED, heroic=True), "g3")
    hero_dests = _dests(generate_moves(game, filter_square="g3"))
    assert {"g6", "d3", "j3", "e5", "i5"} <= hero_dests
    assert "d6" not in hero_dests


def test_navy_terrain_diagonal_blocks_and_attack_ranges() -> None:
    # Navy at c5 is blocked diagonally NE into d6 (0x63)
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "c5": make_piece(PieceType.NAVY, Color.RED),
        }
    )
    c5_dests = _dests(generate_moves(game, filter_square="c5"))
    assert "d6" not in c5_dests
    assert "b6" in c5_dests
    assert "d5" not in c5_dests  # Pure land

    # Navy torpedo (range 4 vs Navy) vs naval gun (range 3 vs land piece) with stay capture
    game2 = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "c4": make_piece(PieceType.NAVY, Color.RED),
            "c8": make_piece(PieceType.NAVY, Color.BLUE),  # Distance 4 -> torpedo allowed
            "f4": make_piece(PieceType.INFANTRY, Color.BLUE),  # Distance 3 on land -> stay capture
            "g4": make_piece(PieceType.TANK, Color.BLUE),  # Distance 4 on land -> out of gun range
        }
    )
    navy_moves = generate_moves(game2, filter_square="c4")
    c8_moves = [m for m in navy_moves if algebraic(m.to_square) == "c8"]
    assert len(c8_moves) == 1 and c8_moves[0].flags == MoveFlag.CAPTURE

    f4_moves = [m for m in navy_moves if algebraic(m.to_square) == "f4"]
    assert len(f4_moves) == 1 and f4_moves[0].flags == MoveFlag.STAY_CAPTURE

    assert not any(algebraic(m.to_square) == "g4" for m in navy_moves)


def test_air_force_dual_capture_water_flyover_and_air_defense() -> None:
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "c4": make_piece(PieceType.AIR_FORCE, Color.RED),
            "a4": make_piece(PieceType.NAVY, Color.BLUE),  # Pure navy zone -> stay capture only
            "e4": make_piece(PieceType.INFANTRY, Color.BLUE),  # Land -> both normal & stay capture
        }
    )
    af_moves = generate_moves(game, filter_square="c4")
    # Cannot land on empty pure water b4
    assert not any(algebraic(m.to_square) == "b4" for m in af_moves)
    # Regular Air Force attacking Navy at a4 enters Navy's level-1 air defense -> SUICIDE_CAPTURE
    a4_flags = {m.flags for m in af_moves if algebraic(m.to_square) == "a4"}
    assert a4_flags == {MoveFlag.SUICIDE_CAPTURE}
    # Heroic Air Force ignores air defense, still cannot land on pure water -> STAY_CAPTURE only
    hero_af_moves = generate_moves_for_piece(
        game, SQUARE_MAP["c4"], make_piece(PieceType.AIR_FORCE, Color.RED, heroic=True)
    )
    assert {m.flags for m in hero_af_moves if algebraic(m.to_square) == "a4"} == {
        MoveFlag.STAY_CAPTURE
    }
    # On land target e4 (not deploy): both CAPTURE and STAY_CAPTURE
    e4_flags = {m.flags for m in af_moves if algebraic(m.to_square) == "e4"}
    assert e4_flags == {MoveFlag.CAPTURE, MoveFlag.STAY_CAPTURE}

    # Air defense zone: single enemy Anti-Air at c6 allows kamikaze capture, blocks landing
    game.put(make_piece(PieceType.ANTI_AIR, Color.BLUE), "c6")
    af_moves_ad = generate_moves(game, filter_square="c4")
    assert not any(algebraic(m.to_square) == "c5" for m in af_moves_ad)  # Protected empty square
    c6_flags = {m.flags for m in af_moves_ad if algebraic(m.to_square) == "c6"}
    assert c6_flags == {MoveFlag.SUICIDE_CAPTURE}
    assert not any(algebraic(m.to_square) == "c8" for m in af_moves_ad)  # Exited zone -> destroyed


def test_commander_flying_general_and_adjacent_capture() -> None:
    # Red Commander f1, Blue Commander f10, unobstructed file f -> Red can capture Blue orthogonally
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "f10": make_piece(PieceType.COMMANDER, Color.BLUE),
        }
    )
    constraints = get_commander_exposure_constraints(game, SQUARE_MAP["f1"], SQUARE_MAP["f10"])
    assert constraints is not None
    assert SQUARE_MAP["f5"] in constraints

    # Non-commander enemy 2 squares away cannot be captured by Commander (adjacent only)
    game2 = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "f3": make_piece(PieceType.INFANTRY, Color.BLUE),
            "e1": make_piece(PieceType.INFANTRY, Color.BLUE),
        }
    )
    cmd_moves = generate_moves(game2, filter_square="f1")
    assert any(
        algebraic(m.to_square) == "e1" and m.flags == MoveFlag.CAPTURE for m in cmd_moves
    )
    assert not any(algebraic(m.to_square) == "f3" for m in cmd_moves)


def test_combination_and_deploy_session_recombine_priority() -> None:
    # Tank at e4 can combine with friendly Infantry at e5
    game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "e4": make_piece(PieceType.TANK, Color.RED),
            "e5": make_piece(PieceType.INFANTRY, Color.RED),
        }
    )
    moves_e4 = generate_moves(game, filter_square="e4")
    assert any(
        algebraic(m.to_square) == "e5" and m.flags == MoveFlag.COMBINATION for m in moves_e4
    )

    # Active deploy session: recombine move overrides plain deploy move to the same target square
    stack = make_piece(
        PieceType.NAVY,
        Color.RED,
        carrying=[make_piece(PieceType.TANK, Color.RED)],
    )
    recombine_move = make_move(
        make_piece(PieceType.TANK, Color.RED),
        color=Color.RED,
        from_square=SQUARE_MAP["c3"],
        to_square=SQUARE_MAP["c5"],
        flags=MoveFlag.DEPLOY | MoveFlag.COMBINATION,
        combined=stack,
    )
    session = _StubSession(
        stack_square=SQUARE_MAP["c3"],
        original_piece=stack,
        remaining=[make_piece(PieceType.TANK, Color.RED)],
        recombine_moves=[recombine_move],
    )
    deploy_game = _StubGame(
        {
            "f1": make_piece(PieceType.COMMANDER, Color.RED),
            "g12": make_piece(PieceType.COMMANDER, Color.BLUE),
            "c3": make_piece(PieceType.TANK, Color.RED),
            "c5": make_piece(PieceType.NAVY, Color.RED),
        },
        session=session,
    )
    deploy_moves = generate_deploy_moves(deploy_game, SQUARE_MAP["c3"])
    c5_moves = [m for m in deploy_moves if algebraic(m.to_square) == "c5"]
    assert len(c5_moves) == 1
    assert c5_moves[0].flags == (MoveFlag.DEPLOY | MoveFlag.COMBINATION)
    assert generate_moves(deploy_game) == deploy_moves
    assert generate_moves_for_piece(deploy_game, SQUARE_MAP["c3"], make_piece(PieceType.TANK))
