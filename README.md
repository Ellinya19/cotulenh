# cotulenh

Pure-Python game engine for CoTuLenh (Commander Chess) by **ellinya**. Built on the Python 3.11+ standard library with zero runtime dependencies and full static typing (`py.typed`).

## Installation

```bash
pip install cotulenh
```

## Quickstart

```python
from cotulenh import SIMPLIFIED_BOARD_FEN, SIMPLIFIED_POSITION, CoTuLenh

# Standard 19-piece setup (Red moves first)
game = CoTuLenh()

# List legal moves (all or filtered by square)
print("Legal moves from c5:", game.legal_moves(square="c5"))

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

# Simplified 17-piece variant (omitting Engineers)
simplified = CoTuLenh(SIMPLIFIED_POSITION)
assert simplified.fen().startswith(SIMPLIFIED_BOARD_FEN)
```

## Game Overview & Rules

### Board & Terrain

- **Grid:** 11 files (`a–k`) × 12 ranks (`1–12`), giving 132 intersections. Red (`r`) starts on ranks `1–5` and moves first; Blue (`b`) starts on ranks `8–12`.
- **Sea (`a–b`):** Pure water; only Navy can occupy empty squares here. Air Force can fly over sea (and combine onto a friendly Navy) but cannot land on empty water.
- **Coastline (`c`):** Mixed terrain shared by both Navy and land units.
- **Inland (`d–k`):** Land territory, except the deep river mouth (`d6, e6, d7, e7`), which is shared terrain accessible to both Navy and land units.
- **River & Fords:** A horizontal river divides ranks `6` and `7`. Files `f` (`f6–f7`) and `h` (`h6–h7`) are shallow fords/bridges crossable by all land units; all other river segments are deep water.

### Pieces

| Piece | Symbol | Standard / Simplified | Movement & Special Abilities |
| :--- | :---: | :---: | :--- |
| **Commander** (*Tư lệnh*) | `C` | 1 / 1 | Slides orthogonally any distance (blocked by pieces); captures orthogonally 1 square (1–2 squares in 8 directions when Heroic), or captures an exposed enemy Commander directly along a clear rank/file. May cross empty sea directly to board a friendly Navy. Cannot directly face the enemy Commander unless shielded in a carrier. |
| **Infantry** (*Bộ binh*) | `I` | 2 / 2 | Moves and captures 1 square orthogonally; stay-captures targets on pure sea (`a–b`). |
| **Tank** (*Xe tăng*) | `T` | 2 / 2 | Moves and captures 1–2 squares orthogonally (blocked by obstacles); stay-captures targets on pure sea; carries 1 of `C`, `I`, or `M`. |
| **Militia** (*Dân quân*) | `M` | 1 / 1 | Moves and captures 1 square orthogonally or diagonally (8 directions); stay-captures targets on pure sea. |
| **Engineer** (*Công binh*) | `E` | 2 / 0 | Moves and captures 1 square orthogonally; crosses deep water and carries 1 heavy piece (`A`, `G`, or `S`) across deep water. |
| **Artillery** (*Pháo binh*) | `A` | 2 / 2 | Moves 1–3 squares (8 directions, blocked on movement); fires over obstacles 1–3 squares; stay-captures on pure sea, occupies on coast `c`; heavy piece. |
| **Anti-Air** (*Cao xạ*) | `G` | 2 / 2 | Moves and captures 1 square orthogonally; projects a radius-1 air defense zone; heavy piece. |
| **Missile** (*Tên lửa phòng không*) | `S` | 1 / 1 | Direct fire up to 2 squares orthogonally and 1 square diagonally (blocked by pieces/HQ); projects a radius-2 air defense zone; heavy piece. |
| **Air Force** (*Không quân*) | `F` | 2 / 2 | Flies 1–4 squares (8 directions) over pieces and sea; chooses occupy or stay capture on land except vs. enemy Air Force (must occupy); carries `T` and/or 1 of `C`, `I`, `M`. |
| **Navy** (*Hải quân*) | `N` | 2 / 2 | Moves up to 4 squares (8 directions) on sea, coast `c`, and river mouth `d6–e7` (passes friendly pieces, blocked by enemies, cannot cross fords `f6–f7`/`h6–h7`). Naval gun fires 1–3 squares over obstacles (stay-captures inland, occupies on `c`/`d6–e7`). Ship-to-ship missile fires 1–4 squares at enemy Navy only (occupies, or stay-captures when firing across land). Projects radius-1 air defense; carries `F` and/or 1 of `C`, `I`, `M`, `T`. |
| **Headquarter** (*Sở chỉ huy*) | `H` | 2 / 2 | Immobile obstacle blocking direct fire (Tank, Missile) but not Artillery; shelters `C` only. Destroying an occupied HQ destroys the Commander inside. Gains 1–2 square 8-way movement and capture if Heroic. |

### Core Mechanics

- **Stay Capture (`_`):** Units attacking across incompatible terrain (land units firing onto sea `a–b`, or Navy shelling inland) destroy the target without leaving their square. Air Force may choose either occupy (`x`) or stay capture (`_`) against non-aircraft land targets, but must occupy (`x`) when capturing an enemy Air Force.
- **Stacking & Deploy (`(...)`, `>`, `&`, `<`):** Compatible units combine onto one carrier (`N`, `F`, `T`, `E`, `H`) and can move as a single stack or deploy individually during one turn session (`commit_session` / `cancel_session`).
- **River Crossing & Heavy Pieces:** Artillery, Anti-Air, and Missile cannot move onto empty squares across deep water; they must cross vertically at the `f` or `h` fords or be carried by an Engineer. When capturing an enemy across the river, heavy pieces may cross and occupy at any river segment.
- **Air Defense (`@`):** Anti-Air (`1`), Navy (`1`), and Missile (`2`) project Euclidean air-defense zones (`dx² + dy² ≤ r²`). Regular Air Force cannot fly through or land in enemy defense zones: attacking a target inside a single zone results in a 1-for-1 trade (`SUICIDE_CAPTURE`), while entering overlapping zones (≥2 defenders) destroys the aircraft. Heroic defenders gain `+1` air-defense radius.
- **Heroic Promotion (`+`) & Last Guard:** Pieces attacking the enemy Commander (or remaining as a side's sole non-commander piece) promote to Heroic, gaining `+1` movement/capture range and 45° diagonal movement. Heroic Air Force gains stealth and ignores all enemy air defense.
- **Flying General (Commander Exposure):** Bare Commanders cannot face each other on an unobstructed rank or file. Exposure is exempt whenever either Commander is carried inside a Tank, Air Force, Headquarter, or Navy.

### Victory, Draw & Material Scoring

- **Win (`1-0` / `0-1`):** Checkmate (`is_checkmate()`) or direct Commander capture (`is_commander_captured()`).
- **Draw (`1/2-1/2`):** Stalemate (`is_stalemate()`), 50-move rule (`is_draw_by_fifty_moves()`, resets on `CAPTURE`, `STAY_CAPTURE`, and `SUICIDE_CAPTURE`), or threefold repetition (`is_threefold_repetition()`, matching board placement and active turn).
- **Material Score:** Use `PIECE_VALUES` (`I/E/G/M=10`, `T/S=20`, `A=30`, `F=40`, `N=80`, `C=100`, `H=0`, plus `HEROIC_VALUE_BONUS=10`) and `game.material_score(color, include_heroic_bonus=True)` to sum a side's pieces (including pieces carried in stacks; `530` per side in standard setup, `510` in the 17-piece variant).

```python
from cotulenh import HEROIC_VALUE_BONUS, PIECE_VALUES, Color, CoTuLenh

game = CoTuLenh()
print(game.material_score(Color.RED), PIECE_VALUES, HEROIC_VALUE_BONUS)
```

## License

Released under the **BSD-2-Clause License**. See [LICENSE](./LICENSE) for full license terms and copyright notices of upstream reference projects.
