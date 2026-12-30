"""SAN/LAN notation helpers, move list helper, and board text formatting."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from typing import Final

from cotulenh.types import (
    CAPTURE_MASK,
    FILES,
    LAND_MASK,
    NAVY_MASK,
    RANKS,
    SQUARE_MAP,
    VALID_PIECE_SYMBOLS,
    Color,
    InternalMove,
    MoveFlag,
    Piece,
    PieceType,
    Square,
    algebraic,
    file,
    rank,
)

_LOGGER = logging.getLogger("cotulenh")

_COMBINATION_GUIDE_RE: Final[re.Pattern[str]] = re.compile(r"\([^)]*\)")
_TRAILING_MODIFIER_RE: Final[re.Pattern[str]] = re.compile(r"[+#]?[?!]*$")

BRIDGE_SQUARES: Final[frozenset[Square]] = frozenset({"f6", "f7", "h6", "h7"})
RIVER_DIVIDER_RANK: Final[int] = 7

_ANSI_RESET: Final[str] = "\x1b[0m"
_ANSI_FG_RED: Final[str] = "\x1b[31m"
_ANSI_FG_BLUE: Final[str] = "\x1b[34m"
_ANSI_BG_BRIDGE_OCCUPIED: Final[str] = "\x1b[43m"
_ANSI_BG_BRIDGE_EMPTY: Final[str] = "\x1b[47m"
_ANSI_BG_MIXED: Final[str] = "\x1b[48;5;194m"
_ANSI_BG_NAVY: Final[str] = "\x1b[48;5;159m"
_ANSI_BG_LAND: Final[str] = "\x1b[48;5;255m"


def add_move(
    moves: list[InternalMove],
    color: Color,
    from_square: int,
    to_square: int,
    piece: Piece,
    other_piece: Piece | None = None,
    flags: MoveFlag = MoveFlag.NORMAL,
) -> None:
    moves.append(
        InternalMove(
            color=color,
            from_square=from_square,
            to_square=to_square,
            piece=piece,
            flags=flags,
            captured=other_piece if (flags & CAPTURE_MASK) else None,
            combined=other_piece if (flags & MoveFlag.COMBINATION) else None,
        )
    )


def make_san_single_piece(piece: Piece) -> str:
    symbol = piece.type.value.upper()
    return f"+{symbol}" if piece.heroic else symbol


def make_san_piece(piece: Piece, delimiter: bool = False) -> str:
    carrier = make_san_single_piece(piece)
    if not piece.carrying:
        return carrier
    carried = "".join(make_san_single_piece(child) for child in piece.carrying)
    sep = "|" if delimiter else ""
    return f"({carrier}{sep}{carried})"


def get_disambiguator(move: InternalMove, moves: Sequence[InternalMove]) -> str:
    from_sq = move.from_square
    to_sq = move.to_square
    piece_type = move.piece.type

    ambiguities = 0
    same_rank = 0
    same_file = 0

    for candidate in moves:
        if (
            candidate.piece.type is piece_type
            and candidate.from_square != from_sq
            and candidate.to_square == to_sq
        ):
            ambiguities += 1
            if rank(from_sq) == rank(candidate.from_square):
                same_rank += 1
            if file(from_sq) == file(candidate.from_square):
                same_file += 1

    if ambiguities == 0:
        return ""

    from_alg = algebraic(from_sq)
    if same_rank > 0 and same_file > 0:
        return from_alg
    if same_file > 0:
        # Matches upstream charAt(1) behavior for SAN parity.
        return from_alg[1]
    return from_alg[0]


def stripped_san(move: str) -> str:
    clean = _COMBINATION_GUIDE_RE.sub("", move)
    return _TRAILING_MODIFIER_RE.sub("", clean)


def infer_piece_type(san: str) -> PieceType | None:
    if not san:
        return None
    char = san[0]
    if char == "+":
        if len(san) < 2:
            return None
        char = san[1]
    lowered = char.lower()
    if lowered in VALID_PIECE_SYMBOLS:
        return PieceType(lowered)
    return None


def move_to_san_lan(
    move: InternalMove,
    moves: Sequence[InternalMove] | None = None,
) -> tuple[str, str]:
    piece_encoded = make_san_piece(move.piece)
    disambiguator = get_disambiguator(move, moves) if moves is not None else ""
    to_alg = algebraic(move.to_square)
    from_alg = algebraic(move.from_square)

    sep_parts: list[str] = []
    if move.flags & MoveFlag.DEPLOY:
        sep_parts.append(">")
    if move.flags & MoveFlag.STAY_CAPTURE:
        sep_parts.append("_")
    if move.flags & MoveFlag.CAPTURE:
        sep_parts.append("x")
    if move.flags & MoveFlag.SUICIDE_CAPTURE:
        sep_parts.append("@")
    if move.flags & MoveFlag.COMBINATION:
        sep_parts.append("&")
    separator = "".join(sep_parts)

    san = f"{piece_encoded}{disambiguator}{separator}{to_alg}"
    lan = f"{piece_encoded}{from_alg}{separator}{to_alg}"
    return san, lan


def _get_board_piece(
    board: Mapping[int, Piece | None] | Sequence[Piece | None],
    square: int,
) -> Piece | None:
    if isinstance(board, Mapping):
        return board.get(square)
    if 0 <= square < len(board):
        return board[square]
    return None


def format_board(
    board: Mapping[int, Piece | None] | Sequence[Piece | None],
    *,
    ansi: bool = True,
) -> str:
    lines: list[str] = ["Current Board:"]

    for rank_label in RANKS:
        display_rank = int(rank_label)
        cells: list[str] = [f"{display_rank:>2} "]
        for file_label in FILES:
            alg = f"{file_label}{rank_label}"
            sq = SQUARE_MAP[alg]
            piece = _get_board_piece(board, sq)

            if piece is not None:
                prefix = "+" if piece.heroic else " "
                symbol = f"{prefix}{piece.type.value.upper()}"
            else:
                symbol = " ·"

            if not ansi:
                cells.append(f"{symbol} ")
                continue

            fg = ""
            if piece is not None:
                fg = _ANSI_FG_RED if piece.color is Color.RED else _ANSI_FG_BLUE

            if alg in BRIDGE_SQUARES:
                bg = _ANSI_BG_BRIDGE_OCCUPIED if piece is not None else _ANSI_BG_BRIDGE_EMPTY
            elif NAVY_MASK[sq] and LAND_MASK[sq]:
                bg = _ANSI_BG_MIXED
            elif NAVY_MASK[sq] and not LAND_MASK[sq]:
                bg = _ANSI_BG_NAVY
            else:
                bg = _ANSI_BG_LAND

            cells.append(f"{bg}{fg}{symbol}{_ANSI_RESET}{bg} {_ANSI_RESET}")

        lines.append("".join(cells))
        if display_rank == RIVER_DIVIDER_RANK:
            lines.append("   ---------------------------------")

    lines.append("    a  b  c  d  e  f  g  h  i  j  k")
    return "\n".join(lines)


def print_board(
    board: Mapping[int, Piece | None] | Sequence[Piece | None],
    *,
    ansi: bool = True,
) -> None:
    _LOGGER.info("\n%s", format_board(board, ansi=ansi))


__all__ = [
    "BRIDGE_SQUARES",
    "add_move",
    "format_board",
    "get_disambiguator",
    "infer_piece_type",
    "make_san_piece",
    "make_san_single_piece",
    "move_to_san_lan",
    "print_board",
    "stripped_san",
]
