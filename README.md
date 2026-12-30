# cotulenh

Pure-Python game engine for CoTuLenh (Commander Chess) using only the Python 3.11+ standard library with full static typing (`py.typed`). Ported from [`@cotulenh/core`](https://github.com/mnoyd/cotulenh-monorepo/tree/main/packages/cotulenh/core) with differential-test rule parity.

## Installation

```bash
pip install cotulenh
```

## Quickstart

```python
from cotulenh import CoTuLenh

game = CoTuLenh()

# List legal moves (all or filtered by square)
moves = game.legal_moves(square="c5")
print("Legal moves from c5:", moves)

# Play moves using SAN or dict/MoveInput
result = game.move("Ic6")
print("Played:", result.san if result else None)
print("FEN:", game.fen())

# Export PGN
game.move("Ic7")
print(game.pgn())

# Undo moves
game.undo()
game.undo()
print("Restored FEN:", game.fen())
```

## License and Attribution

This package is a Python port of `@cotulenh/core` and `@cotulenh/common` from [`mnoyd/cotulenh-monorepo`](https://github.com/mnoyd/cotulenh-monorepo), released under the **BSD-2-Clause License** (see [LICENSE](./LICENSE)). Piece stacking in `src/cotulenh/stacking.py` is a clean-room implementation based on the public CoTuLenh rules.

```text
Copyright (c) 2026, cotulenh Python port contributors
Copyright (c) 2024-2025, Hoang Manh (mnoy.dev@gmail.com) (@cotulenh/core, @cotulenh/common)
Adapted from chess.js, Copyright (c) Jeff Hlywa (jhlywa@gmail.com)
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
   this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
```
