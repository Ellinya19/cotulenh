from __future__ import annotations

import re
from datetime import date

import pytest

from cotulenh import SEVEN_TAG_ROSTER, CoTuLenh, CotulenhError, ErrorCode


def test_header_management() -> None:
    game = CoTuLenh()
    game.set_header("Event", "Test Tournament")
    game.set_header("Red", "Player 1")
    game.set_header("Blue", "Player 2")
    game.set_header("CustomTag", "CustomValue")

    headers = game.get_headers()
    assert headers["Event"] == "Test Tournament"
    assert headers["Red"] == "Player 1"
    assert headers["Blue"] == "Player 2"
    assert headers["CustomTag"] == "CustomValue"

    # Removing a Seven Tag Roster tag resets it to default
    assert game.remove_header("Event") is True
    assert game.get_headers()["Event"] == "?"

    # Removing a custom tag deletes it
    assert game.remove_header("CustomTag") is True
    assert "CustomTag" not in game.get_headers()
    assert game.remove_header("MissingTag") is False


def test_pgn_export_headers_moves_clocks_and_wrap() -> None:
    game = CoTuLenh()
    game.set_header("Event", "Test Game")
    game.set_header("Red", "Red Player")
    game.set_header("Blue", "Blue Player")

    empty_pgn = game.pgn()
    assert '[Event "Test Game"]' in empty_pgn
    assert '[Red "Red Player"]' in empty_pgn
    assert '[Blue "Blue Player"]' in empty_pgn
    assert '[Result "*"]' in empty_pgn
    assert f'[Date "{date.today().year}.' in empty_pgn
    for tag in SEVEN_TAG_ROSTER:
        assert f'[{tag} "' in empty_pgn

    # Custom newline
    assert "\r\n" in game.pgn(newline="\r\n")

    # Custom position includes SetUp and FEN
    custom = CoTuLenh("11/11/11/11/11/5C5/11/11/11/11/11/11 r - - 0 1")
    custom_pgn = custom.pgn()
    assert '[SetUp "1"]' in custom_pgn
    assert '[FEN "' in custom_pgn

    # Export with moves, clocks, and wrapping
    game.move("Ic6")
    game.move("Ic7")
    exported = game.pgn(clocks=["0:10:00", "0:09:55"], max_width=20)
    assert re.search(r"1\.\s+Ic6", exported)
    assert "{[%clk 0:10:00]}" in exported
    assert "{[%clk 0:09:55]}" in exported


def test_pgn_import_roundtrip_and_strict_mode() -> None:
    game = CoTuLenh()
    pgn_headers = """[Event "Test Event"]
[Site "Test Site"]
[Date "2026.01.07"]
[Round "1"]
[Red "Red Player"]
[Blue "Blue Player"]
[Result "*"]

*"""
    assert game.load_pgn(pgn_headers) is True
    assert game.get_headers()["Event"] == "Test Event"
    assert game.get_headers()["Site"] == "Test Site"
    assert game.get_headers()["Red"] == "Red Player"
    assert game.get_headers()["Blue"] == "Blue Player"

    # Custom FEN header import
    custom_fen = "11/11/11/11/11/5C5/11/11/11/11/11/11 r - - 0 1"
    pgn_fen = f'[Event "Custom"]\n[SetUp "1"]\n[FEN "{custom_fen}"]\n[Result "*"]\n\n*'
    game.load_pgn(pgn_fen)
    assert "C" in game.fen()

    # Round-trip headers
    src = CoTuLenh()
    src.set_header("Event", "Round Trip Test")
    src.set_header("Red", "Player A")
    src.set_header("Blue", "Player B")
    exported = src.pgn()

    dst = CoTuLenh()
    dst.load_pgn(exported)
    assert dst.get_headers()["Event"] == "Round Trip Test"
    assert dst.get_headers()["Red"] == "Player A"
    assert dst.get_headers()["Blue"] == "Player B"

    # Comments export and removal
    src.set_comment("Starting position analysis")
    assert src.get_comment() == "Starting position analysis"
    assert "{Starting position analysis}" in src.pgn()
    assert src.remove_comment() == "Starting position analysis"
    assert src.get_comment() is None

    # Strict mode rejects mismatched Result header or invalid move
    active_fen = "6c4/11/11/11/11/11/11/11/11/11/11/6C4 r - - 0 1"
    bad_result = f'[SetUp "1"]\n[FEN "{active_fen}"]\n[Result "1-0"]\n\n1-0'
    with pytest.raises(CotulenhError) as exc_info:
        dst.load_pgn(bad_result, strict=True)
    assert exc_info.value.code is ErrorCode.FEN_INVALID_FORMAT

    # Non-strict mode updates Result header instead of throwing
    assert dst.load_pgn(bad_result, strict=False) is True
    assert dst.get_headers()["Result"] == "*"
