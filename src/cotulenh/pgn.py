"""PGN header constants, export formatting, and PGN parsing for CoTuLenh."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import date
from types import MappingProxyType
from typing import Any, Final, Protocol

from cotulenh.errors import ErrorCode, create_error
from cotulenh.move_session import CommitResult, MoveResult
from cotulenh.types import Color, InternalMove, PieceType, Square

_LOGGER = logging.getLogger("cotulenh")

SEVEN_TAG_ROSTER: Final[Mapping[str, str]] = MappingProxyType(
    {
        "Event": "?",
        "Site": "?",
        "Date": "????.??.??",
        "Round": "?",
        "Red": "?",
        "Blue": "?",
        "Result": "*",
    }
)

SUPPLEMENTAL_TAGS: Final[Mapping[str, str | None]] = MappingProxyType(
    {
        "RedElo": None,
        "BlueElo": None,
        "TimeControl": None,
        "SetUp": None,
        "FEN": None,
        "Termination": None,
        "Annotator": None,
    }
)

HEADER_TEMPLATE: Final[Mapping[str, str | None]] = MappingProxyType(
    {**SEVEN_TAG_ROSTER, **SUPPLEMENTAL_TAGS}
)

_LINE_ENDING_RE: Final[re.Pattern[str]] = re.compile(r"\r\n?")
_HEADER_RE: Final[re.Pattern[str]] = re.compile(r'\[(\w+)\s+"([^"]*)"\]')
_COMMENT_RE: Final[re.Pattern[str]] = re.compile(r"\{([^}]*)\}")
_MOVE_NUM_RE: Final[re.Pattern[str]] = re.compile(r"\d+\.\s+")
_RESULT_END_RE: Final[re.Pattern[str]] = re.compile(r"\s*(1-0|0-1|1/2-1/2|\*)\s*$")
_ANNOTATION_RE: Final[re.Pattern[str]] = re.compile(r"^[!?]+$")
_NAG_RE: Final[re.Pattern[str]] = re.compile(r"^\$\d+$")
_SAN_DECORATOR_RE: Final[re.Pattern[str]] = re.compile(r"[+#!?]+$")
_PERMISSIVE_PGN_MOVE_RE: Final[re.Pattern[str]] = re.compile(
    r"([A-Z])?([a-k]\d{1,2})-?([a-k]\d{1,2})"
)


class PgnGameProtocol(Protocol):
    def fen(self, include_deploy_state: bool = True) -> str: ...

    def turn(self) -> Color: ...

    def clear(self, *, preserve_headers: bool = False) -> None: ...

    def load(
        self,
        fen: str,
        *,
        skip_validation: bool = False,
        preserve_headers: bool = False,
    ) -> None: ...

    def is_game_over(self) -> bool: ...

    def is_checkmate(self) -> bool: ...

    def is_commander_captured(self) -> bool: ...

    def get_commander_square(self, color: Color) -> int: ...

    def moves(self, *, verbose: bool = False) -> list[str] | list[MoveResult]: ...

    def move(
        self,
        move: str | InternalMove | Mapping[str, Any],
        *,
        strict: bool = False,
        auto_commit: bool = True,
        legal: bool = True,
    ) -> MoveResult | None: ...

    def commit_session(self) -> CommitResult: ...

    def has_active_session(self) -> bool: ...

    def pop_history_for_replay(self) -> list[InternalMove | list[InternalMove]]: ...

    def get_raw_headers(self) -> dict[str, str]: ...

    def get_raw_comments(self) -> dict[str, str]: ...

    def set_comment(self, comment: str) -> None: ...


def _resolve_game_result(game: PgnGameProtocol) -> str:
    if game.is_commander_captured():
        red_alive = game.get_commander_square(Color.RED) != -1
        blue_alive = game.get_commander_square(Color.BLUE) != -1
        if red_alive and not blue_alive:
            return "1-0"
        if blue_alive and not red_alive:
            return "0-1"
        return "1/2-1/2"
    if game.is_checkmate():
        return "0-1" if game.turn() is Color.RED else "1-0"
    return "1/2-1/2"


def export_pgn(
    game: PgnGameProtocol,
    *,
    newline: str = "\n",
    max_width: int = 0,
    clocks: Sequence[str] | None = None,
) -> str:
    result: list[str] = []
    end_result = _resolve_game_result(game) if game.is_game_over() else None
    reversed_history = game.pop_history_for_replay()

    headers: dict[str, str | None] = dict(HEADER_TEMPLATE)
    for key, value in game.get_raw_headers().items():
        headers[key] = value

    if not headers.get("Date") or headers.get("Date") == "????.??.??":
        today = date.today()
        headers["Date"] = f"{today.year}.{today.month:02d}.{today.day:02d}"

    if (not headers.get("Result") or headers.get("Result") == "*") and end_result is not None:
        headers["Result"] = end_result

    header_exists = False
    for key in HEADER_TEMPLATE:
        header_val = headers.get(key)
        if header_val is not None:
            result.append(f'[{key} "{header_val}"]{newline}')
            header_exists = True

    for key, header_val in headers.items():
        if key not in HEADER_TEMPLATE and header_val is not None:
            result.append(f'[{key} "{header_val}"]{newline}')
            header_exists = True

    if header_exists and reversed_history:
        result.append(newline)

    comments = game.get_raw_comments()

    def _append_comment(move_string: str, fen_str: str) -> str:
        comment = comments.get(fen_str)
        if comment:
            delim = " " if move_string else ""
            return f"{move_string}{delim}{{{comment}}}"
        return move_string

    move_strings: list[str] = []
    current_move_string = ""

    if not reversed_history:
        move_strings.append(_append_comment("", game.fen()))

    move_index = 0
    for item in reversed_history:
        current_move_string = _append_comment(current_move_string, game.fen())

        move_result: MoveResult | None = None
        if isinstance(item, list):
            for step in item:
                move_result = game.move(step)
            if game.has_active_session():
                commit_res = game.commit_session()
                if commit_res.success and commit_res.result is not None:
                    move_result = commit_res.result
        else:
            move_result = game.move(item)

        if move_result is not None and move_result.completed and move_result.san:
            is_red_move = move_index % 2 == 0
            clock_tag = (
                f" {{[%clk {clocks[move_index]}]}}"
                if clocks is not None and move_index < len(clocks) and clocks[move_index]
                else ""
            )

            if is_red_move:
                if current_move_string:
                    move_strings.append(current_move_string)
                move_num = (move_index // 2) + 1
                current_move_string = f"{move_num}. {move_result.san}{clock_tag}"
            else:
                current_move_string += f" {move_result.san}{clock_tag}"

            move_index += 1

    if current_move_string:
        move_strings.append(_append_comment(current_move_string, game.fen()))

    move_strings.append(headers.get("Result") or "*")

    if max_width == 0:
        return "".join(result) + " ".join(move_strings)

    current_width = 0
    for idx, move_str in enumerate(move_strings):
        if current_width + len(move_str) > max_width and idx != 0:
            if result and result[-1] == " ":
                result.pop()
            result.append(newline)
            current_width = 0
        elif idx != 0:
            result.append(" ")
            current_width += 1
        result.append(move_str)
        current_width += len(move_str)

    return "".join(result)


def _parse_pgn_san_move(
    game: PgnGameProtocol,
    san: str,
    *,
    strict: bool,
) -> MoveResult | None:
    clean_san = _SAN_DECORATOR_RE.sub("", san)
    raw_moves = game.moves(verbose=True)
    legal_moves = [m for m in raw_moves if isinstance(m, MoveResult)]

    for candidate in legal_moves:
        move_san = _SAN_DECORATOR_RE.sub("", candidate.san)
        move_lan = _SAN_DECORATOR_RE.sub("", candidate.lan)
        if move_san == clean_san or move_lan == clean_san:
            to_square: Square = (
                next(iter(candidate.to.keys()))
                if isinstance(candidate.to, dict)
                else candidate.to
            )
            return game.move(
                {
                    "from": candidate.from_square,
                    "to": to_square,
                    "piece": candidate.piece.type,
                }
            )

    if strict:
        return None

    permissive = _PERMISSIVE_PGN_MOVE_RE.search(clean_san)
    if permissive is not None:
        raw_piece, from_sq, to_sq = permissive.group(1), permissive.group(2), permissive.group(3)
        try:
            piece_type = PieceType(raw_piece.lower()) if raw_piece else None
            return game.move({"from": from_sq, "to": to_sq, "piece": piece_type})
        except Exception:
            return None

    return None


def import_pgn(
    game: PgnGameProtocol,
    pgn: str,
    *,
    strict: bool = False,
) -> bool:
    game.clear()
    normalized = _LINE_ENDING_RE.sub("\n", pgn)

    headers = game.get_raw_headers()
    last_header_end = 0
    for match in _HEADER_RE.finditer(normalized):
        headers[match.group(1)] = match.group(2)
        last_header_end = match.end()

    fen_header = headers.get("FEN")
    if fen_header and headers.get("SetUp") == "1":
        game.load(fen_header, preserve_headers=True)

    move_section = normalized[last_header_end:].strip()
    comments_by_pos: list[tuple[int, str]] = []
    source_section = move_section

    def _capture_comment(match: re.Match[str]) -> str:
        before = source_section[: match.start()]
        cleaned_before = _MOVE_NUM_RE.sub("", before).replace("...", "")
        tokens_before = [
            tok
            for tok in cleaned_before.split()
            if tok and not _ANNOTATION_RE.match(tok) and not _NAG_RE.match(tok)
        ]
        comments_by_pos.append((len(tokens_before), match.group(1)))
        return " "

    move_section = _COMMENT_RE.sub(_capture_comment, move_section)
    move_section = _RESULT_END_RE.sub("", move_section)

    cleaned_moves = _MOVE_NUM_RE.sub("", move_section).replace("...", "")
    move_tokens = [tok for tok in cleaned_moves.split() if tok]

    starting_comment = next((text for pos, text in comments_by_pos if pos == 0), None)
    if starting_comment is not None:
        game.set_comment(starting_comment)

    move_index = 0
    for token in move_tokens:
        if not token or _ANNOTATION_RE.match(token) or _NAG_RE.match(token):
            continue

        try:
            move_result = _parse_pgn_san_move(game, token, strict=strict)
            if move_result is None:
                raise create_error(
                    ErrorCode.MOVE_INVALID_DESTINATION,
                    f"Invalid move in PGN: {token}",
                    {"move": token},
                )
            move_index += 1
            pos_comment = next((text for pos, text in comments_by_pos if pos == move_index), None)
            if pos_comment is not None:
                game.set_comment(pos_comment)
        except Exception:
            if strict:
                raise
            _LOGGER.warning("Skipping invalid move in PGN: %s", token)

    actual_result = _resolve_game_result(game) if game.is_game_over() else "*"

    headers = game.get_raw_headers()
    header_result = headers.get("Result")
    if header_result and header_result != actual_result:
        if strict:
            raise create_error(
                ErrorCode.FEN_INVALID_FORMAT,
                f'Result header "{header_result}" doesn\'t match game state "{actual_result}"',
                {"header_result": header_result, "actual_result": actual_result},
            )
        _LOGGER.warning(
            'Result header "%s" does not match game state "%s", updating header',
            header_result,
            actual_result,
        )
        headers["Result"] = actual_result

    return True


__all__ = [
    "HEADER_TEMPLATE",
    "SEVEN_TAG_ROSTER",
    "SUPPLEMENTAL_TAGS",
    "PgnGameProtocol",
    "export_pgn",
    "import_pgn",
]
