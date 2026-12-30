from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from cotulenh.errors import (
    CotulenhError,
    ErrorCode,
    FenLocation,
    ValidateFenOptions,
    ValidationError,
    ValidationErrorCategory,
    ValidationResult,
    create_error,
)


def test_error_codes_match_upstream() -> None:
    expected = {
        "FEN_INVALID_FORMAT",
        "FEN_INVALID_PIECE",
        "FEN_INVALID_RANK_COUNT",
        "FEN_INVALID_FILE_COUNT",
        "FEN_MISMATCH_PARENTHESES",
        "BOARD_INVALID_SQUARE",
        "BOARD_INVALID_TERRAIN",
        "COMMANDER_LIMIT_EXCEEDED",
        "MOVE_INVALID_DESTINATION",
        "MOVE_NO_PIECE_TO_MOVE",
        "MOVE_PIECE_NOT_FOUND",
        "COMBINATION_FAILED",
        "CAPTURE_INVALID_TARGET",
        "SESSION_INVALID_OPERATION",
        "INTERNAL_INCONSISTENCY",
        "UNKNOWN_ERROR",
        "APP_UNKNOWN_ERROR",
    }
    assert {code.value for code in ErrorCode} == expected
    assert len(ErrorCode) == 17


def test_validation_error_categories() -> None:
    assert {cat.value for cat in ValidationErrorCategory} == {
        "structure",
        "lexical",
        "semantic",
        "terrain",
        "combination",
        "roundtrip",
    }


def test_cotulenh_error_default_message_and_serialization() -> None:
    err = CotulenhError(ErrorCode.BOARD_INVALID_TERRAIN)
    assert isinstance(err, Exception)
    assert err.code is ErrorCode.BOARD_INVALID_TERRAIN
    assert err.message == "CoTuLenh Error: BOARD_INVALID_TERRAIN"
    assert str(err) == err.message
    assert err.metadata is None
    assert err.to_dict() == {
        "name": "CotulenhError",
        "message": "CoTuLenh Error: BOARD_INVALID_TERRAIN",
        "code": "BOARD_INVALID_TERRAIN",
        "metadata": None,
    }


def test_create_error_copies_metadata() -> None:
    meta = {"square": "a1"}
    err = create_error(ErrorCode.BOARD_INVALID_SQUARE, "Invalid square", meta)
    meta["square"] = "b2"

    assert err.code is ErrorCode.BOARD_INVALID_SQUARE
    assert err.message == "Invalid square"
    assert err.metadata == {"square": "a1"}
    assert err.to_dict()["metadata"] == {"square": "a1"}


def test_validation_dataclasses_and_immutability() -> None:
    location = FenLocation(rank=12, file=0, token_index=0, char_index=3, context="x")
    error = ValidationError(
        code=ErrorCode.FEN_INVALID_PIECE,
        message="Invalid piece 'x'",
        category=ValidationErrorCategory.LEXICAL,
        location=location,
    )
    result = ValidationResult(valid=False, errors=(error,))
    opts = ValidateFenOptions()

    assert not result.valid
    assert result.errors == (error,)
    assert opts == ValidateFenOptions(
        check_semantics=False, round_trip_test=False, throw_on_error=False
    )

    with pytest.raises(FrozenInstanceError):
        result.valid = True  # type: ignore[misc]
