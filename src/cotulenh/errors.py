"""Error codes, exception types, and FEN validation result structures."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    FEN_INVALID_FORMAT = "FEN_INVALID_FORMAT"
    FEN_INVALID_PIECE = "FEN_INVALID_PIECE"
    FEN_INVALID_RANK_COUNT = "FEN_INVALID_RANK_COUNT"
    FEN_INVALID_FILE_COUNT = "FEN_INVALID_FILE_COUNT"
    FEN_MISMATCH_PARENTHESES = "FEN_MISMATCH_PARENTHESES"

    BOARD_INVALID_SQUARE = "BOARD_INVALID_SQUARE"
    BOARD_INVALID_TERRAIN = "BOARD_INVALID_TERRAIN"
    COMMANDER_LIMIT_EXCEEDED = "COMMANDER_LIMIT_EXCEEDED"
    MOVE_INVALID_DESTINATION = "MOVE_INVALID_DESTINATION"
    MOVE_NO_PIECE_TO_MOVE = "MOVE_NO_PIECE_TO_MOVE"
    MOVE_PIECE_NOT_FOUND = "MOVE_PIECE_NOT_FOUND"
    COMBINATION_FAILED = "COMBINATION_FAILED"
    CAPTURE_INVALID_TARGET = "CAPTURE_INVALID_TARGET"

    SESSION_INVALID_OPERATION = "SESSION_INVALID_OPERATION"
    INTERNAL_INCONSISTENCY = "INTERNAL_INCONSISTENCY"

    UNKNOWN_ERROR = "UNKNOWN_ERROR"
    APP_UNKNOWN_ERROR = "APP_UNKNOWN_ERROR"


class ValidationErrorCategory(StrEnum):
    STRUCTURE = "structure"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    TERRAIN = "terrain"
    COMBINATION = "combination"
    ROUNDTRIP = "roundtrip"


@dataclass(frozen=True, slots=True)
class FenLocation:
    rank: int | None = None
    file: int | None = None
    token_index: int | None = None
    char_index: int | None = None
    context: str | None = None


@dataclass(frozen=True, slots=True)
class ValidationError:
    code: ErrorCode
    message: str
    category: ValidationErrorCategory
    location: FenLocation | None = None


@dataclass(frozen=True, slots=True)
class ValidationResult:
    valid: bool
    errors: tuple[ValidationError, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidateFenOptions:
    check_semantics: bool = False
    round_trip_test: bool = False
    throw_on_error: bool = False


class CotulenhError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        resolved_message = message if message else f"CoTuLenh Error: {code.value}"
        super().__init__(resolved_message)
        self.code = code
        self.message = resolved_message
        self.metadata: dict[str, Any] | None = dict(metadata) if metadata is not None else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": type(self).__name__,
            "message": self.message,
            "code": self.code.value,
            "metadata": self.metadata,
        }


def create_error(
    code: ErrorCode,
    message: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> CotulenhError:
    return CotulenhError(code=code, message=message, metadata=metadata)


__all__ = [
    "CotulenhError",
    "ErrorCode",
    "FenLocation",
    "ValidateFenOptions",
    "ValidationError",
    "ValidationErrorCategory",
    "ValidationResult",
    "create_error",
]
