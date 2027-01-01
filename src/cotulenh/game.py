"""Main CoTuLenh game engine: board state, move legality, sessions, and game status."""

from __future__ import annotations

import logging
import re
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, overload

from cotulenh.air_defense import (
    BASE_AIR_DEFENSE_CONFIG,
    AirDefenseResult,
    get_air_defense_influence,
    get_check_air_defense_zone,
    update_air_defense,
)
from cotulenh.errors import ErrorCode, ValidationResult, create_error
from cotulenh.fen import FenValidationOptions, validate_fen, validate_fen_format
from cotulenh.move_apply import (
    AttackerInfo,
    MoveCommandInterface,
    MoveSequenceCommandInterface,
    create_move_command,
)
from cotulenh.move_generation import (
    ALL_OFFSETS,
    DIAGONAL_OFFSETS,
    generate_moves,
    get_commander_exposure_constraints,
    get_opposite_offset,
    get_piece_movement_config,
)
from cotulenh.move_session import (
    CommitResult,
    DeployStateView,
    MoveResult,
    MoveSession,
    handle_move,
)
from cotulenh.notation import (
    format_board,
    infer_piece_type,
    make_san_piece,
    move_to_san_lan,
    print_board,
    stripped_san,
)
from cotulenh.pgn import SEVEN_TAG_ROSTER, export_pgn, import_pgn
from cotulenh.stacking import (
    clone_piece,
    combine_pieces,
    extract_pieces,
    flatten_piece,
    has_commander,
)
from cotulenh.types import (
    BOARD_FILES,
    BOARD_RANKS,
    DEFAULT_POSITION,
    GRID_SIZE,
    GRID_STRIDE,
    HEROIC_VALUE_BONUS,
    LAND_MASK,
    NAVY_MASK,
    PIECE_VALUES,
    SQUARE_MAP,
    VALID_SQUARES,
    AirDefense,
    AirDefenseInfluence,
    Color,
    GameOptions,
    GameStateMetadata,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    algebraic,
    is_digit,
    is_square_on_board,
    rank,
    swap_color,
)

_LOGGER = logging.getLogger("cotulenh")

_MOVES_CACHE_MAX_SIZE: Final[int] = 1000
_MAX_ATTACKER_DISTANCE: Final[int] = 5
_FIFTY_MOVE_HALF_MOVES: Final[int] = 100
_THREEFOLD_THRESHOLD: Final[int] = 3
_DIAGONAL_OFFSET_SET: Final[frozenset[int]] = frozenset(DIAGONAL_OFFSETS)

_PERMISSIVE_SAN_RE: Final[re.Pattern[str]] = re.compile(
    r"^(\(.*\))?(\+)?([CITMEAGSFNH])?([a-k]?(?:1[0-2]|[1-9])?)([x<>+&-]|>x|>&)?([a-k](?:1[0-2]|[1-9]))([#^]?)?$"
)
_STRIP_CAPTURE_OPS_RE: Final[re.Pattern[str]] = re.compile(r"[x<>+&-]|>x")


class _BoundedMovesCache:
    __slots__ = ("_data", "_max_size")

    def __init__(self, max_size: int = _MOVES_CACHE_MAX_SIZE) -> None:
        self._max_size = max_size
        self._data: OrderedDict[str, list[InternalMove]] = OrderedDict()

    def get(self, key: str) -> list[InternalMove] | None:
        value = self._data.get(key)
        if value is not None:
            self._data.move_to_end(key)
        return value

    def set(self, key: str, value: list[InternalMove]) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        if len(self._data) > self._max_size:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()


@dataclass(frozen=True, slots=True)
class MoveInput:
    from_square: Square
    to_square: Square
    piece: PieceType | None = None
    stay: bool | None = None
    deploy: bool | None = None


@dataclass(frozen=True, slots=True)
class BoardCell:
    square: Square
    type: PieceType
    color: Color
    heroic: bool


@dataclass(slots=True)
class _HistoryEntry:
    command: MoveCommandInterface | MoveSequenceCommandInterface


def _parse_piece_type_arg(value: PieceType | str | None) -> PieceType | None:
    if value is None or isinstance(value, PieceType):
        return value
    return PieceType(value.lower())


class CoTuLenh:
    def __init__(
        self,
        fen: str = DEFAULT_POSITION,
        options: GameOptions | None = None,
    ) -> None:
        self._options: GameOptions = options if options is not None else GameOptions()
        self._moves_cache = _BoundedMovesCache()
        self._board: list[Piece | None] = [None] * GRID_SIZE
        self._turn: Color = Color.RED
        self._headers: dict[str, str] = {}
        self._commanders: dict[Color, int] = {Color.RED: -1, Color.BLUE: -1}
        self._half_moves: int = 0
        self._move_number: int = 1
        self._history: list[_HistoryEntry] = []
        self._comments: dict[str, str] = {}
        self._position_count: dict[str, int] = {}
        self._session: MoveSession | None = None
        self._air_defense: AirDefense = {Color.RED: {}, Color.BLUE: {}}

        self.load(fen)

    def get_options(self) -> GameOptions:
        return self._options

    @classmethod
    def check_fen(
        cls,
        fen: str,
        *,
        check_semantics: bool = True,
        throw_on_error: bool = False,
        round_trip_test: bool = False,
    ) -> ValidationResult:
        opts = FenValidationOptions(
            check_semantics=check_semantics,
            throw_on_error=throw_on_error,
            round_trip_test=round_trip_test,
        )

        def _load_for_check() -> dict[Color, int]:
            game = cls()
            game.load(fen, skip_validation=True)
            return dict(game._commanders)

        return validate_fen(fen, opts, _load_for_check)

    def get_metadata(self) -> GameStateMetadata:
        return GameStateMetadata(
            turn=self._turn,
            half_moves=self._half_moves,
            move_number=self._move_number,
            fen=self._headers.get("FEN") or self.fen(),
        )

    def set_metadata(self, metadata: GameStateMetadata) -> None:
        self._turn = metadata.turn
        self._half_moves = metadata.half_moves
        self._move_number = metadata.move_number
        self._headers["SetUp"] = "1"
        self._headers["FEN"] = metadata.fen
        self._moves_cache.clear()

    @staticmethod
    def _position_key(fen: str) -> str:
        tokens = fen.strip().split()
        if len(tokens) >= 2:
            return f"{tokens[0]} {tokens[1]}"
        return fen.strip()

    def increment_position_count(self, fen: str) -> None:
        key = self._position_key(fen)
        self._position_count[key] = self._position_count.get(key, 0) + 1

    def decrement_position_count(self, fen: str) -> None:
        key = self._position_key(fen)
        count = self._position_count.get(key, 0)
        if count <= 1:
            self._position_count.pop(key, None)
        else:
            self._position_count[key] = count - 1

    def clear_moves_cache(self) -> None:
        self._moves_cache.clear()

    def clear(self, *, preserve_headers: bool = False) -> None:
        self._moves_cache.clear()
        self._board = [None] * GRID_SIZE
        self._commanders = {Color.RED: -1, Color.BLUE: -1}
        self._turn = Color.RED
        self._half_moves = 0
        self._move_number = 1
        self._history = []
        self._comments = {}
        if not preserve_headers:
            self._headers = {}
        self._position_count = {}
        self._air_defense = {Color.RED: {}, Color.BLUE: {}}
        self._headers.pop("SetUp", None)
        self._headers.pop("FEN", None)
        self._session = None

    def load(
        self,
        fen: str,
        *,
        skip_validation: bool = False,
        preserve_headers: bool = False,
    ) -> None:
        self._moves_cache.clear()
        tokens = fen.strip().split()
        position = tokens[0] if tokens else ""

        self.clear(preserve_headers=preserve_headers)

        if not skip_validation:
            result = validate_fen_format(fen)
            if not result.valid:
                first = result.errors[0]
                raise create_error(first.code, first.message)

        ranks = position.split("/")
        if len(ranks) != BOARD_RANKS:
            raise create_error(
                ErrorCode.FEN_INVALID_RANK_COUNT,
                f"Invalid FEN: expected {BOARD_RANKS} ranks, got {len(ranks)}",
                {"expected": BOARD_RANKS, "actual": len(ranks)},
            )

        parsing_stack = False
        next_heroic = False
        for r in range(BOARD_RANKS):
            rank_str = ranks[r]
            col = 0
            i = 0
            length = len(rank_str)
            while i < length:
                char = rank_str[i]
                if is_digit(char):
                    num_str = char
                    if char == "1" and i + 1 < length and is_digit(rank_str[i + 1]):
                        i += 1
                        num_str += rank_str[i]
                    col += int(num_str)
                    if col > BOARD_FILES:
                        raise create_error(
                            ErrorCode.FEN_INVALID_FILE_COUNT,
                            f"Invalid FEN: rank {BOARD_RANKS - r} has too many squares "
                            f"({rank_str})",
                            {"rank_index": BOARD_RANKS - r, "rank_content": rank_str},
                        )
                elif char == "+":
                    next_heroic = True
                elif char == "(":
                    parsing_stack = True
                elif char == ")":
                    if not parsing_stack:
                        raise create_error(
                            ErrorCode.FEN_MISMATCH_PARENTHESES,
                            f"Invalid FEN: ) without matching ( in rank {BOARD_RANKS - r}",
                            {"rank_index": BOARD_RANKS - r},
                        )
                    parsing_stack = False
                    col += 1
                else:
                    color = Color.RED if char < "a" else Color.BLUE
                    piece = Piece(
                        color=color,
                        type=PieceType(char.lower()),
                        heroic=next_heroic,
                    )
                    self.put(piece, algebraic(r * GRID_STRIDE + col), allow_combine=True)
                    if not parsing_stack:
                        col += 1
                    next_heroic = False
                i += 1

            if parsing_stack:
                raise create_error(
                    ErrorCode.FEN_MISMATCH_PARENTHESES,
                    f"Invalid FEN: ) without matching ( in rank {BOARD_RANKS - r}",
                    {"rank_index": BOARD_RANKS - r},
                )
            if next_heroic:
                raise create_error(
                    ErrorCode.FEN_INVALID_FORMAT,
                    f"Invalid FEN: + without matching piece in rank {BOARD_RANKS - r}",
                    {"rank_index": BOARD_RANKS - r},
                )

        if len(tokens) > 1 and tokens[1] in (Color.RED.value, Color.BLUE.value):
            self._turn = Color(tokens[1])
        else:
            self._turn = Color.RED

        if len(tokens) > 4:
            try:
                self._half_moves = int(tokens[4])
            except ValueError:
                self._half_moves = 0
        else:
            self._half_moves = 0

        if len(tokens) > 5:
            try:
                parsed_move_num = int(tokens[5])
                self._move_number = parsed_move_num if parsed_move_num > 0 else 1
            except ValueError:
                self._move_number = 1
        else:
            self._move_number = 1

        self._update_position_counts()
        self._air_defense = update_air_defense(self)

    def _update_position_counts(self) -> None:
        current_fen = self.fen()
        self.increment_position_count(current_fen)
        self._headers["SetUp"] = "1"
        self._headers["FEN"] = current_fen

    def fen(self, include_deploy_state: bool = True) -> str:
        if include_deploy_state and self._session is not None and self._session.is_deploy:
            return self._session.to_fen_string()

        parts: list[str] = []
        empty = 0

        for idx, sq in enumerate(VALID_SQUARES):
            piece = self._board[sq]
            if piece is not None:
                if empty > 0:
                    parts.append(str(empty))
                    empty = 0
                san = make_san_piece(piece, delimiter=False)
                parts.append(san if piece.color is Color.RED else san.lower())
            else:
                empty += 1

            if idx + 1 < len(VALID_SQUARES) and rank(VALID_SQUARES[idx + 1]) != rank(sq):
                if empty > 0:
                    parts.append(str(empty))
                    empty = 0
                parts.append("/")

        if empty > 0:
            parts.append(str(empty))

        placement = "".join(parts)
        return f"{placement} {self._turn.value} - - {self._half_moves} {self._move_number}"

    def get(
        self,
        square: Square | int,
        piece_type: PieceType | None = None,
    ) -> Piece | None:
        if isinstance(square, int) and not isinstance(square, bool):
            sq = square
            if not (0 <= sq < GRID_SIZE):
                return None
        elif isinstance(square, str):
            mapped = SQUARE_MAP.get(square)
            if mapped is None:
                return None
            sq = mapped
        else:
            return None

        piece = self._board[sq]
        if piece is None:
            return None
        if piece_type is None or piece.type is piece_type:
            return piece
        for child in piece.carrying:
            if child.type is piece_type:
                return child
        return None

    def put(
        self,
        piece: Piece,
        square: Square,
        allow_combine: bool = False,
    ) -> bool:
        if square not in SQUARE_MAP:
            raise create_error(
                ErrorCode.BOARD_INVALID_SQUARE,
                f"Invalid square: {square}",
                {"square": square},
            )
        sq = SQUARE_MAP[square]

        if not allow_combine:
            self._validate_placement_terrain(piece.type, sq)

        new_piece = clone_piece(piece)

        if allow_combine:
            existing = self._board[sq]
            if existing is not None:
                all_pieces = [*flatten_piece(existing), *flatten_piece(new_piece)]
                combined = combine_pieces(all_pieces)
                if combined is None:
                    raise create_error(
                        ErrorCode.COMBINATION_FAILED,
                        f"Failed to combine pieces at {algebraic(sq)}",
                        {"square": algebraic(sq)},
                    )
                new_piece = combined
            self._validate_placement_terrain(new_piece.type, sq)

        new_has_commander = has_commander(new_piece)
        color = new_piece.color

        if (
            new_has_commander
            and self._commanders[color] != -1
            and self._commanders[color] != sq
        ):
            raise create_error(
                ErrorCode.COMMANDER_LIMIT_EXCEEDED,
                f"Commander limit reached for {color.value}",
                {"color": color.value},
            )

        current = self._board[sq]
        if (
            current is not None
            and has_commander(current)
            and current.color is not color
            and self._commanders[current.color] == sq
        ):
            self._commanders[current.color] = -1

        self._board[sq] = new_piece
        if new_has_commander:
            self._commanders[color] = sq

        if new_piece.type in BASE_AIR_DEFENSE_CONFIG:
            self._air_defense = update_air_defense(self)

        return True

    @staticmethod
    def _validate_placement_terrain(piece_type: PieceType, sq: int) -> None:
        if piece_type is PieceType.NAVY:
            if not NAVY_MASK[sq]:
                raise create_error(
                    ErrorCode.BOARD_INVALID_TERRAIN,
                    f"Invalid terrain: Navy cannot be placed on {algebraic(sq)}",
                    {"square": algebraic(sq), "type": piece_type.value},
                )
        elif not LAND_MASK[sq]:
            raise create_error(
                ErrorCode.BOARD_INVALID_TERRAIN,
                f"Invalid terrain: {piece_type.value} cannot be placed on {algebraic(sq)}",
                {"square": algebraic(sq), "type": piece_type.value},
            )

    def remove(
        self,
        square: Square,
        piece_to_remove: Piece | None = None,
    ) -> Piece | None:
        sq = SQUARE_MAP.get(square)
        if sq is None:
            return None
        current = self._board[sq]
        if current is None:
            return None

        if piece_to_remove is not None:
            extracted, remaining = extract_pieces(current, piece_to_remove)
            self._board[sq] = remaining
        else:
            extracted = current
            self._board[sq] = None

        self._update_after_removal(extracted, sq)
        return extracted

    def _update_after_removal(self, removed_piece: Piece, sq: int) -> None:
        color = removed_piece.color
        if has_commander(removed_piece) and self._commanders[color] == sq:
            self._commanders[color] = -1

        if removed_piece.type in BASE_AIR_DEFENSE_CONFIG or any(
            child.type in BASE_AIR_DEFENSE_CONFIG for child in removed_piece.carrying
        ):
            self._air_defense = update_air_defense(self)

    def _get_moves_cache_key(
        self,
        *,
        legal: bool,
        piece_type: PieceType | None,
        square: Square | None,
        deploy: bool,
    ) -> str:
        fen = self.fen()
        if deploy:
            deploy_state = f"{square}:{self._turn.value}"
        elif self._session is not None:
            deploy_state = f"session:{len(self._session.moves)}"
        else:
            deploy_state = "none"
        pt_str = piece_type.value if piece_type is not None else ""
        sq_str = square or ""
        return f"{fen}|deploy:{deploy_state}|legal:{legal}|pieceType:{pt_str}|square:{sq_str}"

    def _moves(
        self,
        *,
        legal: bool = True,
        piece_type: PieceType | None = None,
        square: Square | None = None,
        deploy: bool = False,
    ) -> list[InternalMove]:
        if deploy and square is None:
            raise create_error(
                ErrorCode.MOVE_INVALID_DESTINATION,
                "Deploy move error: square is required",
            )

        cache_key = self._get_moves_cache_key(
            legal=legal, piece_type=piece_type, square=square, deploy=deploy
        )
        cached = self._moves_cache.get(cache_key)
        if cached is not None:
            return cached

        us = self._turn
        square_filter: Square | int | None = (
            SQUARE_MAP[square] if (deploy and square is not None) else square
        )
        all_moves = generate_moves(self, square_filter, piece_type)
        result = self._filter_legal_moves(all_moves, us) if legal else all_moves

        self._moves_cache.set(cache_key, result)
        return result

    def get_legal_internal_moves(self) -> list[InternalMove]:
        return self._moves(legal=True)

    def has_legal_moves_from(self, square: Square) -> bool:
        return len(self._moves(square=square, legal=True)) > 0

    def _is_commander_exposed(self, color: Color) -> bool:
        us_sq = self._commanders[color]
        them_sq = self._commanders[swap_color(color)]
        if us_sq == -1 or them_sq == -1:
            return False
        us_piece = self._board[us_sq]
        them_piece = self._board[them_sq]
        if (
            us_piece is None
            or them_piece is None
            or us_piece.type is not PieceType.COMMANDER
            or them_piece.type is not PieceType.COMMANDER
        ):
            return False
        constraints = get_commander_exposure_constraints(self, us_sq, them_sq)
        return constraints is not None and us_sq in constraints

    def get_commander_square(self, color: Color) -> int:
        return self._commanders[color]

    def _filter_legal_moves(self, moves: list[InternalMove], us: Color) -> list[InternalMove]:
        legal_moves: list[InternalMove] = []

        for move in moves:
            try:
                is_deploy = bool(move.flags & MoveFlag.DEPLOY)
                if is_deploy:
                    from_piece = self.get(move.from_square)
                    stack_has_commander = from_piece is not None and has_commander(from_piece)
                    if self._session is not None or stack_has_commander:
                        legal_moves.append(move)
                        continue

                command = self._execute_temporarily(move)
                if not self.is_commander_in_danger(us):
                    legal_moves.append(move)

                command.undo()
                self._moves_cache.clear()
            except Exception as exc:
                _LOGGER.error("Error during move validation, restoring state: %s", exc)
                self._session = None

        return legal_moves

    @overload
    def moves(
        self,
        *,
        verbose: Literal[False] = False,
        square: Square | None = None,
        piece_type: PieceType | None = None,
        legal: bool = True,
    ) -> list[str]: ...

    @overload
    def moves(
        self,
        *,
        verbose: Literal[True],
        square: Square | None = None,
        piece_type: PieceType | None = None,
        legal: bool = True,
    ) -> list[MoveResult]: ...

    @overload
    def moves(
        self,
        *,
        verbose: bool = False,
        square: Square | None = None,
        piece_type: PieceType | None = None,
        legal: bool = True,
    ) -> list[str] | list[MoveResult]: ...

    def moves(
        self,
        *,
        verbose: bool = False,
        square: Square | None = None,
        piece_type: PieceType | None = None,
        legal: bool = True,
    ) -> list[str] | list[MoveResult]:
        internal_moves = self._moves(square=square, piece_type=piece_type, legal=legal)
        if verbose:
            current_fen = self.fen()
            results: list[MoveResult] = []
            for move in internal_moves:
                san, lan = move_to_san_lan(move, internal_moves)
                flags_str = MoveResult.flags_to_string(move.flags)
                results.append(
                    MoveResult.create(
                        color=move.color,
                        from_square=algebraic(move.from_square),
                        to=algebraic(move.to_square),
                        piece=move.piece,
                        captured=move.captured,
                        flags=flags_str,
                        before=current_fen,
                        after="?",
                        san=san,
                        lan=lan,
                    )
                )
            return results
        return [move_to_san_lan(move, internal_moves)[0] for move in internal_moves]

    @overload
    def legal_moves(
        self,
        *,
        verbose: Literal[False] = False,
        square: Square | None = None,
        piece_type: PieceType | None = None,
    ) -> list[str]: ...

    @overload
    def legal_moves(
        self,
        *,
        verbose: Literal[True],
        square: Square | None = None,
        piece_type: PieceType | None = None,
    ) -> list[MoveResult]: ...

    @overload
    def legal_moves(
        self,
        *,
        verbose: bool = False,
        square: Square | None = None,
        piece_type: PieceType | None = None,
    ) -> list[str] | list[MoveResult]: ...

    def legal_moves(
        self,
        *,
        verbose: bool = False,
        square: Square | None = None,
        piece_type: PieceType | None = None,
    ) -> list[str] | list[MoveResult]:
        return self.moves(
            verbose=verbose,
            square=square,
            piece_type=piece_type,
            legal=True,
        )

    def _execute_temporarily(self, move: InternalMove) -> MoveCommandInterface:
        command = create_move_command(self, move)
        command.execute()
        self._moves_cache.clear()
        return command

    def _undo_move(self) -> InternalMove | list[InternalMove] | None:
        if not self._history:
            return None
        entry = self._history.pop()
        command = entry.command
        command.undo()
        self._session = None
        self._moves_cache.clear()
        if hasattr(command, "moves"):
            return list(command.moves)
        return command.move

    def undo(self) -> None:
        if self._session is not None and not self._session.is_empty:
            self._session.undo_last_move()
            self._moves_cache.clear()
            return

        if self._session is not None:
            self._session = None
            return

        self._undo_move()

    def cancel_session(self) -> None:
        if self._session is not None:
            self._session.cancel()
            self._session = None
            self._moves_cache.clear()

    def get_session(self) -> MoveSession | None:
        return self._session

    def set_session(self, session: MoveSession | None) -> None:
        self._session = session

    def get_deploy_state(self) -> DeployStateView | None:
        return self._session.get_deploy_view() if self._session is not None else None

    def commit_session(self) -> CommitResult:
        if self._session is None:
            return CommitResult(success=False, reason="No active session to commit")
        if not self._session.moves:
            return CommitResult(success=False, reason="Cannot commit empty session")

        try:
            commit_data = self._session.commit()
            self._history.append(_HistoryEntry(command=commit_data.command))
            self.set_session(None)
            return CommitResult(success=True, result=commit_data.result)
        except Exception as exc:
            return CommitResult(success=False, reason=str(exc))

    def can_commit_session(self) -> bool:
        if self._session is None or self._session.is_empty:
            return False
        return self._session.can_commit()

    def get_attackers(
        self,
        square: int,
        attacker_color: Color,
        assume_target_type: PieceType | None = None,
    ) -> list[AttackerInfo]:
        attackers: list[AttackerInfo] = []
        if assume_target_type is not None:
            is_land_piece = assume_target_type is not PieceType.NAVY
        else:
            target = self.get(square)
            is_land_piece = target is None or target.type is not PieceType.NAVY

        for offset in ALL_OFFSETS:
            current_square = square
            piece_blocking = False
            distance = 0
            is_offset_diagonal = offset in _DIAGONAL_OFFSET_SET

            while distance < _MAX_ATTACKER_DISTANCE:
                current_square += offset
                distance += 1

                if not is_square_on_board(current_square):
                    break

                piece = self._board[current_square]
                if piece is None:
                    continue

                if piece.color is attacker_color:
                    for single_piece in flatten_piece(piece):
                        config = get_piece_movement_config(
                            single_piece.type, single_piece.heroic
                        )
                        if not config.can_move_diagonal and is_offset_diagonal:
                            continue

                        capture_range = config.capture_range
                        if is_land_piece and config.special_rules.navy_attack_mechanisms:
                            capture_range -= 1
                        if (
                            is_offset_diagonal
                            and config.special_rules.missile_special_range
                            and distance > config.move_range - 1
                        ):
                            continue

                        if distance > capture_range:
                            continue

                        if piece_blocking and not config.capture_ignores_piece_blocking:
                            continue

                        air_force_can_capture = True
                        if single_piece.type is PieceType.AIR_FORCE:
                            check_ad = get_check_air_defense_zone(
                                self,
                                current_square,
                                swap_color(attacker_color),
                                get_opposite_offset(offset),
                                single_piece.heroic,
                            )
                            res = AirDefenseResult.SAFE_PASS
                            step = 0
                            while res is not AirDefenseResult.DESTROYED and step < distance:
                                res = check_ad()
                                step += 1
                            air_force_can_capture = res is not AirDefenseResult.DESTROYED

                        if air_force_can_capture:
                            attackers.append(
                                AttackerInfo(square=current_square, type=single_piece.type)
                            )

                piece_blocking = True

        return attackers

    def is_commander_in_danger(self, color: Color) -> bool:
        return self._is_commander_attacked(color) or self._is_commander_exposed(color)

    def _is_commander_attacked(self, color: Color) -> bool:
        king_sq = self._commanders[color]
        if king_sq == -1:
            return True
        return len(self.get_attackers(king_sq, swap_color(color))) > 0

    def is_check(self) -> bool:
        return self._is_commander_attacked(self._turn)

    def is_checkmate(self) -> bool:
        return self.is_check() and len(self._moves(legal=True)) == 0

    def is_draw_by_fifty_moves(self) -> bool:
        return self._half_moves >= _FIFTY_MOVE_HALF_MOVES

    def is_threefold_repetition(self) -> bool:
        key = self._position_key(self.fen(include_deploy_state=False))
        return self._position_count.get(key, 0) >= _THREEFOLD_THRESHOLD

    def is_stalemate(self) -> bool:
        return not self.is_check() and len(self._moves()) == 0

    def is_draw(self) -> bool:
        return (
            self.is_draw_by_fifty_moves()
            or self.is_threefold_repetition()
            or self.is_stalemate()
        )

    def is_commander_captured(self) -> bool:
        return self._commanders[Color.RED] == -1 or self._commanders[Color.BLUE] == -1

    def is_game_over(self) -> bool:
        if self._session is not None and self._session.is_deploy:
            return False
        return self.is_checkmate() or self.is_draw() or self.is_commander_captured()

    def _move_from_san(self, move: str, strict: bool = False) -> InternalMove | None:
        clean_move = stripped_san(move)
        piece_type = infer_piece_type(clean_move)
        moves = self._moves(legal=True, piece_type=piece_type)

        for candidate in moves:
            san, lan = move_to_san_lan(candidate, moves)
            if clean_move == stripped_san(san) or clean_move == stripped_san(lan):
                return candidate

        if strict:
            return None

        match = _PERMISSIVE_SAN_RE.match(clean_move)
        parsed_piece_type: PieceType | None = None
        from_str = ""
        to_str = ""
        overly_disambiguated = False

        if match is not None:
            raw_piece = match.group(3)
            parsed_piece_type = PieceType(raw_piece.lower()) if raw_piece else None
            from_str = match.group(4) or ""
            to_str = match.group(6) or ""
            if len(from_str) == 1:
                overly_disambiguated = True

        if not to_str:
            return None

        moves = self._moves(legal=True, piece_type=parsed_piece_type)
        to_sq = SQUARE_MAP.get(to_str)
        if to_sq is None:
            return None

        for candidate in moves:
            cur_san, cur_lan = move_to_san_lan(candidate, moves)
            if not from_str:
                if clean_move in (
                    _STRIP_CAPTURE_OPS_RE.sub("", stripped_san(cur_san)),
                    _STRIP_CAPTURE_OPS_RE.sub("", stripped_san(cur_lan)),
                ):
                    return candidate
            elif (
                (parsed_piece_type is None or parsed_piece_type is candidate.piece.type)
                and SQUARE_MAP.get(from_str) == candidate.from_square
                and to_sq == candidate.to_square
            ):
                return candidate
            elif overly_disambiguated:
                sq_alg = algebraic(candidate.from_square)
                if (
                    (parsed_piece_type is None or parsed_piece_type is candidate.piece.type)
                    and to_sq == candidate.to_square
                    and (from_str == sq_alg[0] or from_str == sq_alg[1])
                ):
                    return candidate

        return None

    def _move_from_object(
        self,
        move: InternalMove | MoveInput | Mapping[str, Any],
        *,
        legal: bool = True,
    ) -> InternalMove:
        input_internal: InternalMove | None = None

        if isinstance(move, InternalMove):
            input_internal = move
            from_sq = move.from_square
            to_sq = move.to_square
            piece_type: PieceType | None = move.piece.type
            stay_filter: bool | None = bool(move.flags & MoveFlag.STAY_CAPTURE)
            deploy_filter: bool | None = bool(move.flags & MoveFlag.DEPLOY)
        elif isinstance(move, MoveInput):
            mapped_from = SQUARE_MAP.get(move.from_square)
            mapped_to = SQUARE_MAP.get(move.to_square)
            if mapped_from is None or mapped_to is None:
                raise ValueError(f"Invalid square in move input: {move!r}")
            from_sq = mapped_from
            to_sq = mapped_to
            piece_type = move.piece
            stay_filter = move.stay
            deploy_filter = move.deploy
        else:
            raw_from = move.get("from_square", move.get("from"))
            raw_to = move.get("to_square", move.get("to"))
            if isinstance(raw_from, str) and isinstance(raw_to, str):
                mapped_from = SQUARE_MAP.get(raw_from)
                mapped_to = SQUARE_MAP.get(raw_to)
                if mapped_from is None or mapped_to is None:
                    raise ValueError(f"Invalid square in move object: {move!r}")
                from_sq = mapped_from
                to_sq = mapped_to
            elif isinstance(raw_from, int) and isinstance(raw_to, int):
                if not is_square_on_board(raw_from) or not is_square_on_board(raw_to):
                    raise ValueError(f"Invalid square index in move object: {move!r}")
                from_sq = raw_from
                to_sq = raw_to
            else:
                raise ValueError(f"Invalid move object: {move!r}")

            piece_type = _parse_piece_type_arg(move.get("piece"))
            raw_stay = move.get("stay")
            raw_deploy = move.get("deploy")
            stay_filter = raw_stay if isinstance(raw_stay, bool) else None
            deploy_filter = raw_deploy if isinstance(raw_deploy, bool) else None

        legal_moves = self._moves(
            legal=legal,
            square=algebraic(from_sq),
            piece_type=piece_type,
        )

        found_moves: list[InternalMove] = []
        for candidate in legal_moves:
            is_stay = bool(candidate.flags & MoveFlag.STAY_CAPTURE)
            is_deploy = bool(candidate.flags & MoveFlag.DEPLOY)
            if (
                candidate.from_square == from_sq
                and candidate.to_square == to_sq
                and (piece_type is None or candidate.piece.type is piece_type)
                and (stay_filter is None or stay_filter is is_stay)
                and (deploy_filter is None or deploy_filter is is_deploy)
            ):
                found_moves.append(candidate)

        if not found_moves:
            raise ValueError(f"No matching legal move found: {move!r}")
        if len(found_moves) > 1:
            raise ValueError(f"Multiple matching legal moves found: {move!r}")

        found = found_moves[0]
        if input_internal is not None and input_internal.flags == found.flags:
            return InternalMove(
                color=input_internal.color,
                from_square=input_internal.from_square,
                to_square=input_internal.to_square,
                piece=input_internal.piece,
                flags=input_internal.flags,
                captured=input_internal.captured,
                combined=input_internal.combined,
            )

        return found

    def move(
        self,
        move: str | InternalMove | MoveInput | Mapping[str, Any],
        *,
        strict: bool = False,
        auto_commit: bool = True,
        legal: bool = True,
    ) -> MoveResult | None:
        internal_move: InternalMove | None
        if isinstance(move, str):
            internal_move = self._move_from_san(move, strict=strict)
        else:
            internal_move = self._move_from_object(move, legal=legal)

        if internal_move is None:
            raise ValueError(f"Invalid or illegal move: {move!r}")

        return handle_move(self, internal_move, auto_commit=auto_commit)

    def turn(self) -> Color:
        return self._turn

    def board(self) -> list[list[BoardCell | None]]:
        rows: list[list[BoardCell | None]] = []
        for r in range(BOARD_RANKS):
            row: list[BoardCell | None] = []
            for f in range(BOARD_FILES):
                sq = r * GRID_STRIDE + f
                piece = self._board[sq]
                if piece is not None:
                    row.append(
                        BoardCell(
                            square=algebraic(sq),
                            type=piece.type,
                            color=piece.color,
                            heroic=piece.heroic,
                        )
                    )
                else:
                    row.append(None)
            rows.append(row)
        return rows

    @overload
    def history(self, *, verbose: Literal[False] = False) -> list[str]: ...

    @overload
    def history(self, *, verbose: Literal[True]) -> list[MoveResult]: ...

    @overload
    def history(self, *, verbose: bool = False) -> list[str] | list[MoveResult]: ...

    def history(self, *, verbose: bool = False) -> list[str] | list[MoveResult]:
        replay_queue: list[InternalMove | list[InternalMove]] = []
        while self._history:
            undone = self._undo_move()
            if undone is not None:
                replay_queue.insert(0, undone)

        results: list[MoveResult] = []
        for item in replay_queue:
            if isinstance(item, list):
                last_result: MoveResult | None = None
                for move in item:
                    last_result = self.move(move)
                if self._session is not None:
                    commit_res = self.commit_session()
                    if commit_res.success and commit_res.result is not None:
                        last_result = commit_res.result
                if last_result is not None and last_result.completed:
                    results.append(last_result)
            else:
                res = self.move(item)
                if res is not None and res.completed:
                    results.append(res)

        if verbose:
            return results
        return [r.san for r in results]

    def get_heroic_status(
        self,
        square: Square | int,
        piece_type: PieceType | None = None,
    ) -> bool:
        piece = self.get(square, piece_type)
        return piece.heroic if piece is not None else False

    def set_heroic_status(
        self,
        square: Square | int,
        piece_type: PieceType | None,
        heroic: bool,
    ) -> bool:
        if isinstance(square, int) and not isinstance(square, bool):
            sq = square
            if not (0 <= sq < GRID_SIZE):
                return False
        elif isinstance(square, str):
            mapped = SQUARE_MAP.get(square)
            if mapped is None:
                return False
            sq = mapped
        else:
            return False

        piece_at_sq = self._board[sq]
        if piece_at_sq is None:
            return False

        if piece_type is None or piece_at_sq.type is piece_type:
            piece_at_sq.heroic = heroic
            if piece_at_sq.type in BASE_AIR_DEFENSE_CONFIG:
                self._air_defense = update_air_defense(self)
            self._moves_cache.clear()
            return True

        for idx, child in enumerate(piece_at_sq.carrying):
            if child.type is piece_type:
                updated_carrying = list(piece_at_sq.carrying)
                updated_carrying[idx] = Piece(
                    color=child.color,
                    type=child.type,
                    carrying=list(child.carrying),
                    heroic=heroic,
                )
                self._board[sq] = Piece(
                    color=piece_at_sq.color,
                    type=piece_at_sq.type,
                    carrying=updated_carrying,
                    heroic=piece_at_sq.heroic,
                )
                if child.type in BASE_AIR_DEFENSE_CONFIG:
                    self._air_defense = update_air_defense(self)
                self._moves_cache.clear()
                return True

        return False

    def get_air_defense(self) -> AirDefense:
        return self._air_defense

    def get_air_defense_influence(self) -> AirDefenseInfluence:
        return get_air_defense_influence(self)

    def material_score(self, color: Color, *, include_heroic_bonus: bool = True) -> int:
        total = 0
        for sq in VALID_SQUARES:
            piece = self._board[sq]
            if piece is None or piece.color is not color:
                continue
            for part in flatten_piece(piece):
                total += PIECE_VALUES[part.type]
                if include_heroic_bonus and part.heroic:
                    total += HEROIC_VALUE_BONUS
        return total

    def move_number(self) -> int:
        return self._move_number

    def half_moves(self) -> int:
        return self._half_moves

    def get_comment(self) -> str | None:
        return self._comments.get(self.fen())

    def set_comment(self, comment: str) -> None:
        self._comments[self.fen()] = comment

    def remove_comment(self) -> str | None:
        return self._comments.pop(self.fen(), None)

    def set_header(self, key: str, value: str) -> dict[str, str]:
        self._headers[key] = value
        return self.get_headers()

    def get_headers(self) -> dict[str, str]:
        return dict(self._headers)

    def remove_header(self, key: str) -> bool:
        if key in self._headers:
            if key in SEVEN_TAG_ROSTER:
                self._headers[key] = SEVEN_TAG_ROSTER[key]
            else:
                del self._headers[key]
            return True
        return False

    def has_active_session(self) -> bool:
        return self._session is not None

    def pop_history_for_replay(self) -> list[InternalMove | list[InternalMove]]:
        replay_queue: list[InternalMove | list[InternalMove]] = []
        while self._history:
            undone = self._undo_move()
            if undone is not None:
                replay_queue.insert(0, undone)
        return replay_queue

    def get_raw_headers(self) -> dict[str, str]:
        return self._headers

    def get_raw_comments(self) -> dict[str, str]:
        return self._comments

    def pgn(
        self,
        *,
        newline: str = "\n",
        max_width: int = 0,
        clocks: Sequence[str] | None = None,
    ) -> str:
        return export_pgn(self, newline=newline, max_width=max_width, clocks=clocks)

    def load_pgn(self, pgn: str, *, strict: bool = False) -> bool:
        return import_pgn(self, pgn, strict=strict)

    def format_board(self, *, ansi: bool = True) -> str:
        return format_board(self._board, ansi=ansi)

    def print_board(self, *, ansi: bool = True) -> None:
        print_board(self._board, ansi=ansi)

    def clone_from_fen(self, fen: str) -> CoTuLenh:
        return CoTuLenh(fen, options=self._options)


def validate_fen_string(fen: str) -> bool:
    return CoTuLenh.check_fen(fen).valid


__all__ = [
    "BoardCell",
    "CoTuLenh",
    "MoveInput",
    "validate_fen_string",
]
