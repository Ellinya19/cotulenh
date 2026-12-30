from __future__ import annotations

import pytest

from cotulenh.errors import (
    CotulenhError,
    ErrorCode,
    ValidationErrorCategory,
    create_error,
)
from cotulenh.fen import FenValidationOptions, validate_fen, validate_fen_format
from cotulenh.types import DEFAULT_POSITION, SQUARE_MAP, Color


def test_validate_fen_format_valid_cases() -> None:
    assert validate_fen_format(DEFAULT_POSITION).valid
    assert validate_fen_format("11/11/11/11/11/11/11/11/11/11/11/11 r - - 0 1").valid
    assert validate_fen_format("11/11/11/11/11/11/11/11/11/11/10C/11 r - - 0 1").valid
    assert validate_fen_format("+C10/11/11/11/11/11/11/11/11/11/11/11 r - - 0 1").valid
    assert validate_fen_format("11/11/11/11/11/11/11/11/11/11/11/2(cit)8 r - - 0 1").valid
    assert validate_fen_format("11/11/11/11/11/11/11/11/11/11/11/2(+cit)8 r - - 0 1").valid
    assert validate_fen_format("cimteagsfn1/11/11/11/11/11/11/11/11/11/11/11 r - - 0 1").valid
    assert validate_fen_format("c10/11/11/11/11/11/11/11/11/11/11/11 b - - 0 1").valid
    assert validate_fen_format(
        "2c8/5h1h3/4s2(FTM)3/11/2iag6/3n7/5A5/11/11/8S2/5H1H3/10C r - - 0 1"
    ).valid


@pytest.mark.parametrize(
    ("fen", "expected_code", "expected_substr", "expected_category"),
    [
        (
            "11/11/11/11/11/11/11/11/11/11/11 r - - 0 1",
            ErrorCode.FEN_INVALID_RANK_COUNT,
            "Expected 12 ranks",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11/11 r - - 0 1",
            ErrorCode.FEN_INVALID_RANK_COUNT,
            "Expected 12 ranks",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11 r - -",
            ErrorCode.FEN_INVALID_FORMAT,
            "Expected at least 6 FEN tokens",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11 w - - 0 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "Invalid turn 'w'",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11 r KQkq - 0 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "Castling field must be",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11 r - e3 0 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "En passant field must be",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11 r - - -1 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "Invalid half move count",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/11 r - - 0 0",
            ErrorCode.FEN_INVALID_FORMAT,
            "Invalid move number",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/x11/11 r - - 0 1",
            ErrorCode.FEN_INVALID_PIECE,
            "Invalid character 'x'",
            ValidationErrorCategory.LEXICAL,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/01/11 r - - 0 1",
            ErrorCode.FEN_INVALID_FILE_COUNT,
            "out of range",
            ValidationErrorCategory.LEXICAL,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/12/11 r - - 0 1",
            ErrorCode.FEN_INVALID_FILE_COUNT,
            "out of range",
            ValidationErrorCategory.LEXICAL,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/(c11/11 r - - 0 1",
            ErrorCode.FEN_MISMATCH_PARENTHESES,
            "Unclosed parenthesis",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/c)11/11 r - - 0 1",
            ErrorCode.FEN_MISMATCH_PARENTHESES,
            "Unmatched closing parenthesis",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/((c))11/11 r - - 0 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "Nested parentheses",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/++c11/11 r - - 0 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "Double heroic marker",
            ValidationErrorCategory.LEXICAL,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/c1+/11 r - - 0 1",
            ErrorCode.FEN_INVALID_FORMAT,
            "Dangling heroic marker",
            ValidationErrorCategory.LEXICAL,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/1c r - - 0 1",
            ErrorCode.FEN_INVALID_FILE_COUNT,
            "has 2 squares",
            ValidationErrorCategory.STRUCTURE,
        ),
        (
            "11/11/11/11/11/11/11/11/11/11/11/1c1 r - - 0 1",
            ErrorCode.FEN_INVALID_FILE_COUNT,
            "has 3 squares",
            ValidationErrorCategory.STRUCTURE,
        ),
    ],
)
def test_validate_fen_format_invalid_cases(
    fen: str,
    expected_code: ErrorCode,
    expected_substr: str,
    expected_category: ValidationErrorCategory,
) -> None:
    result = validate_fen_format(fen)
    assert not result.valid
    assert any(
        err.code is expected_code
        and expected_substr in err.message
        and err.category is expected_category
        for err in result.errors
    )


def test_validate_fen_error_collection_and_location() -> None:
    multi_err = validate_fen_format("11/11/11/11/11/11/11/11/11/11/11/11 w - - -1 1")
    assert not multi_err.valid
    assert len(multi_err.errors) > 1

    bad_char = validate_fen_format("11/11/11/11/11/11/11/11/11/11/x11/11 r - - 0 1")
    err = next(e for e in bad_char.errors if e.code is ErrorCode.FEN_INVALID_PIECE)
    assert err.location is not None
    assert err.location.rank == 2
    assert err.location.context == "x"


def test_validate_fen_semantics_and_throw_on_error() -> None:
    ok = validate_fen(
        DEFAULT_POSITION,
        FenValidationOptions(check_semantics=True, throw_on_error=True),
        lambda: {Color.RED: SQUARE_MAP["g1"], Color.BLUE: SQUARE_MAP["g12"]},
    )
    assert ok.valid

    missing_cmd = validate_fen(
        "11/11/11/11/11/11/11/11/11/11/11/11 r - - 0 1",
        FenValidationOptions(check_semantics=True),
        lambda: {Color.RED: -1, Color.BLUE: -1},
    )
    assert not missing_cmd.valid
    assert len(missing_cmd.errors) == 2

    def _raise_terrain() -> dict[Color, int]:
        raise create_error(ErrorCode.BOARD_INVALID_TERRAIN, "Bad terrain")

    terrain_res = validate_fen(
        DEFAULT_POSITION,
        FenValidationOptions(check_semantics=True),
        _raise_terrain,
    )
    assert not terrain_res.valid
    assert terrain_res.errors[0].code is ErrorCode.BOARD_INVALID_TERRAIN
    assert terrain_res.errors[0].category is ValidationErrorCategory.TERRAIN

    with pytest.raises(CotulenhError) as exc_info:
        validate_fen(
            "11/11/11/11/11/11/11/11/11/11/11/11 w - - 0 1",
            FenValidationOptions(throw_on_error=True),
            lambda: {Color.RED: 0, Color.BLUE: 1},
        )
    assert exc_info.value.code is ErrorCode.FEN_INVALID_FORMAT
