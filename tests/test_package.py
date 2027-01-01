from __future__ import annotations

import cotulenh


def test_package_version() -> None:
    assert cotulenh.__version__ == "0.3.0"
    assert cotulenh.SIMPLIFIED_BOARD_FEN
    assert cotulenh.SIMPLIFIED_POSITION
    assert cotulenh.PIECE_VALUES
    assert cotulenh.HEROIC_VALUE_BONUS == 10
