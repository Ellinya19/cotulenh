# cotulenh

Pure-Python game engine for CoTuLenh (Commander Chess), ported from [`@cotulenh/core`](https://github.com/mnoyd/cotulenh-monorepo/tree/main/packages/cotulenh/core).

## Features

- Python 3.11+ standard library only (zero external runtime dependencies).
- Pythonic API using `snake_case`, `Enum`, `dataclass`, and full static type annotations (`py.typed`).
- Complete Commander Chess rules: 11×12 board with water/coastal/land/bridge terrain, air defense zones and kamikaze checks, piece stacking (clean-room implementation), multi-step deploy sessions and recombination, stay capture, flying general, heroic promotions, Last Guard rule, FEN validation, SAN/LAN notation, and PGN import/export.
- Verified for 100% rule parity against `@cotulenh/core` via unit tests and differential testing (`scripts/diff_test.py`).

## Quick Start

```python
from cotulenh import CoTuLenh

game = CoTuLenh()
print(game.fen())

moves = game.moves(square="c5")
result = game.move("Ic6")
print(result.san, game.turn())

game.undo()
```

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check src tests
mypy src tests
```

## License and Attribution

Licensed under **BSD-2-Clause** (see [LICENSE](./LICENSE)).

Ported from `@cotulenh/core` and `@cotulenh/common`, Copyright (c) 2024–2025, Hoang Manh (`mnoy.dev@gmail.com`), adapted from `chess.js` by Jeff Hlywa (`jhlywa@gmail.com`). Piece stacking in `src/cotulenh/stacking.py` is a clean-room implementation based on the public CoTuLenh game rules.
