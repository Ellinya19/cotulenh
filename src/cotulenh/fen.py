"""FEN format and semantic validation."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from cotulenh.errors import (
    CotulenhError,
    ErrorCode,
    FenLocation,
    ValidationError,
    ValidationErrorCategory,
    ValidationResult,
    create_error,
)
from cotulenh.types import BOARD_FILES, BOARD_RANKS, VALID_PIECE_SYMBOLS, Color, is_digit

_MIN_FEN_TOKENS: Final[int] = 6
_NON_NEGATIVE_INT_RE: Final[re.Pattern[str]] = re.compile(r"^\d+$")
_POSITIVE_INT_RE: Final[re.Pattern[str]] = re.compile(r"^[1-9]\d*$")

_ERROR_CODE_CATEGORIES: Final[Mapping[ErrorCode, ValidationErrorCategory]] = MappingProxyType(
    {
        ErrorCode.BOARD_INVALID_TERRAIN: ValidationErrorCategory.TERRAIN,
        ErrorCode.COMBINATION_FAILED: ValidationErrorCategory.COMBINATION,
        ErrorCode.COMMANDER_LIMIT_EXCEEDED: ValidationErrorCategory.SEMANTIC,
        ErrorCode.FEN_INVALID_RANK_COUNT: ValidationErrorCategory.STRUCTURE,
        ErrorCode.FEN_INVALID_FILE_COUNT: ValidationErrorCategory.STRUCTURE,
        ErrorCode.FEN_MISMATCH_PARENTHESES: ValidationErrorCategory.STRUCTURE,
        ErrorCode.FEN_INVALID_PIECE: ValidationErrorCategory.LEXICAL,
    }
)


def _categorize_error_code(code: ErrorCode) -> ValidationErrorCategory:
    return _ERROR_CODE_CATEGORIES.get(code, ValidationErrorCategory.SEMANTIC)


@dataclass(frozen=True, slots=True)
class FenValidationOptions:
    check_semantics: bool = True
    throw_on_error: bool = False
    round_trip_test: bool = False


def _validate_rank(rank_str: str, display_rank: int) -> list[ValidationError]:
    errors: list[ValidationError] = []
    col = 0
    in_parens = False
    paren_depth = 0
    last_was_plus = False

    i = 0
    length = len(rank_str)
    while i < length:
        char = rank_str[i]

        if is_digit(char):
            num_str = char
            if char == "1" and i + 1 < length and is_digit(rank_str[i + 1]):
                i += 1
                num_str += rank_str[i]
            num = int(num_str)
            if num < 1 or num > BOARD_FILES:
                errors.append(
                    ValidationError(
                        code=ErrorCode.FEN_INVALID_FILE_COUNT,
                        message=f"Empty count {num} out of range (1-{BOARD_FILES})",
                        category=ValidationErrorCategory.LEXICAL,
                        location=FenLocation(rank=display_rank, char_index=i, context=num_str),
                    )
                )
            col += num
            last_was_plus = False
        elif char == "+":
            if last_was_plus:
                errors.append(
                    ValidationError(
                        code=ErrorCode.FEN_INVALID_FORMAT,
                        message="Double heroic marker '++' not allowed",
                        category=ValidationErrorCategory.LEXICAL,
                        location=FenLocation(rank=display_rank, char_index=i, context="++"),
                    )
                )
            last_was_plus = True
        elif char == "(":
            paren_depth += 1
            if paren_depth > 1:
                errors.append(
                    ValidationError(
                        code=ErrorCode.FEN_INVALID_FORMAT,
                        message="Nested parentheses not supported",
                        category=ValidationErrorCategory.STRUCTURE,
                        location=FenLocation(rank=display_rank, char_index=i),
                    )
                )
            in_parens = True
            last_was_plus = False
        elif char == ")":
            paren_depth -= 1
            if paren_depth < 0:
                errors.append(
                    ValidationError(
                        code=ErrorCode.FEN_MISMATCH_PARENTHESES,
                        message="Unmatched closing parenthesis",
                        category=ValidationErrorCategory.STRUCTURE,
                        location=FenLocation(rank=display_rank, char_index=i, context=")"),
                    )
                )
            in_parens = paren_depth > 0
            col += 1
            last_was_plus = False
        elif char.lower() in VALID_PIECE_SYMBOLS:
            if not in_parens:
                col += 1
            last_was_plus = False
        else:
            errors.append(
                ValidationError(
                    code=ErrorCode.FEN_INVALID_PIECE,
                    message=f"Invalid character '{char}' in FEN",
                    category=ValidationErrorCategory.LEXICAL,
                    location=FenLocation(rank=display_rank, char_index=i, context=char),
                )
            )
            last_was_plus = False

        i += 1

    if paren_depth > 0:
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_MISMATCH_PARENTHESES,
                message=f"Unclosed parenthesis in rank {display_rank}",
                category=ValidationErrorCategory.STRUCTURE,
                location=FenLocation(rank=display_rank),
            )
        )

    if last_was_plus:
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"Dangling heroic marker '+' at end of rank {display_rank}",
                category=ValidationErrorCategory.LEXICAL,
                location=FenLocation(rank=display_rank),
            )
        )

    if col != BOARD_FILES:
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FILE_COUNT,
                message=f"Rank {display_rank} has {col} squares, expected {BOARD_FILES}",
                category=ValidationErrorCategory.STRUCTURE,
                location=FenLocation(rank=display_rank),
            )
        )

    return errors


def validate_fen_format(fen: str) -> ValidationResult:
    errors: list[ValidationError] = []
    tokens = fen.strip().split()

    if len(tokens) < _MIN_FEN_TOKENS:
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"Expected at least {_MIN_FEN_TOKENS} FEN tokens, got {len(tokens)}",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )
        return ValidationResult(valid=False, errors=tuple(errors))

    placement, turn, castling, en_passant, half_moves, move_number = tokens[:_MIN_FEN_TOKENS]

    if turn not in (Color.RED.value, Color.BLUE.value):
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"Invalid turn '{turn}', expected 'r' or 'b'",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )

    if castling != "-":
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"Castling field must be '-', got '{castling}'",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )

    if en_passant != "-":
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"En passant field must be '-', got '{en_passant}'",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )

    if not _NON_NEGATIVE_INT_RE.match(half_moves):
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"Invalid half move count '{half_moves}'",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )

    if not _POSITIVE_INT_RE.match(move_number):
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=f"Invalid move number '{move_number}'",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )

    ranks = placement.split("/")
    if len(ranks) != BOARD_RANKS:
        errors.append(
            ValidationError(
                code=ErrorCode.FEN_INVALID_RANK_COUNT,
                message=f"Expected {BOARD_RANKS} ranks, got {len(ranks)}",
                category=ValidationErrorCategory.STRUCTURE,
            )
        )
        return ValidationResult(valid=False, errors=tuple(errors))

    for idx, rank_str in enumerate(ranks):
        errors.extend(_validate_rank(rank_str, BOARD_RANKS - idx))

    return ValidationResult(valid=len(errors) == 0, errors=tuple(errors))


def _metadata_to_location(metadata: Mapping[str, Any] | None) -> FenLocation | None:
    if not metadata:
        return None
    rank_val = metadata.get("rank")
    file_val = metadata.get("file")
    token_val = metadata.get("token_index")
    char_val = metadata.get("char_index")
    context_val = metadata.get("context")
    if all(v is None for v in (rank_val, file_val, token_val, char_val, context_val)):
        return None
    return FenLocation(
        rank=rank_val if isinstance(rank_val, int) else None,
        file=file_val if isinstance(file_val, int) else None,
        token_index=token_val if isinstance(token_val, int) else None,
        char_index=char_val if isinstance(char_val, int) else None,
        context=context_val if isinstance(context_val, str) else None,
    )


def _location_to_metadata(location: FenLocation | None) -> dict[str, Any] | None:
    if location is None:
        return None
    data: dict[str, Any] = {}
    if location.rank is not None:
        data["rank"] = location.rank
    if location.file is not None:
        data["file"] = location.file
    if location.token_index is not None:
        data["token_index"] = location.token_index
    if location.char_index is not None:
        data["char_index"] = location.char_index
    if location.context is not None:
        data["context"] = location.context
    return data or None


def _exception_to_result(exc: Exception) -> ValidationResult:
    if isinstance(exc, CotulenhError):
        return ValidationResult(
            valid=False,
            errors=(
                ValidationError(
                    code=exc.code,
                    message=exc.message,
                    category=_categorize_error_code(exc.code),
                    location=_metadata_to_location(exc.metadata),
                ),
            ),
        )
    return ValidationResult(
        valid=False,
        errors=(
            ValidationError(
                code=ErrorCode.FEN_INVALID_FORMAT,
                message=str(exc),
                category=ValidationErrorCategory.SEMANTIC,
            ),
        ),
    )


def validate_fen(
    fen: str,
    options: FenValidationOptions | None,
    load_fen: Callable[[], Mapping[Color, int]],
) -> ValidationResult:
    opts = options if options is not None else FenValidationOptions()

    format_result = validate_fen_format(fen)
    if not format_result.valid:
        if opts.throw_on_error:
            first = format_result.errors[0]
            raise create_error(
                first.code,
                first.message,
                _location_to_metadata(first.location),
            )
        return format_result

    if opts.check_semantics:
        try:
            commanders = load_fen()
            errors: list[ValidationError] = []
            if commanders.get(Color.RED, -1) == -1:
                errors.append(
                    ValidationError(
                        code=ErrorCode.FEN_INVALID_FORMAT,
                        message="Expected 1 red commander, found 0",
                        category=ValidationErrorCategory.SEMANTIC,
                    )
                )
            if commanders.get(Color.BLUE, -1) == -1:
                errors.append(
                    ValidationError(
                        code=ErrorCode.FEN_INVALID_FORMAT,
                        message="Expected 1 blue commander, found 0",
                        category=ValidationErrorCategory.SEMANTIC,
                    )
                )
            if errors:
                if opts.throw_on_error:
                    raise create_error(errors[0].code, errors[0].message)
                return ValidationResult(valid=False, errors=tuple(errors))
        except Exception as exc:
            if opts.throw_on_error:
                raise
            return _exception_to_result(exc)

    return ValidationResult(valid=True, errors=())


__all__ = [
    "FenValidationOptions",
    "validate_fen",
    "validate_fen_format",
]
