from __future__ import annotations

import cotulenh


def test_package_version() -> None:
    assert isinstance(cotulenh.__version__, str)
    assert cotulenh.__version__
