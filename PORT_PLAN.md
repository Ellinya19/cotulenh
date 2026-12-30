# Kế hoạch Port `@cotulenh/core` sang Python (`cotulenh`)

- **Nguồn tham chiếu**: `https://github.com/mnoyd/cotulenh-monorepo` (thư mục cục bộ `ref_ts/`)
- **Commit đối chiếu**: `fd0a130106d6ffa4f7d7e73ebea449a842d057fe` (`2026-04-12`)
- **Mục tiêu**: Port 100% logic game của `@cotulenh/core` sang Python 3.11+ chuẩn PyPI, không dùng runtime dependency ngoài, API theo chuẩn Pythonic (`snake_case`, `Enum`, `dataclass`, `py.typed`).

---

## 1. Giấy phép nguồn gốc và lưu ý pháp lý

| Gói trong `ref_ts/` | Giấy phép | Ghi chú tuân thủ khi phát hành PyPI |
| --- | --- | --- |
| `packages/cotulenh/core` | **BSD-2-Clause** (`Copyright (c) 2025, Hoang Manh`, chuyển thể từ `chess.js` của Jeff Hlywa) | Bắt buộc giữ nguyên copyright notice, danh sách 2 điều kiện và tuyên bố miễn trừ trách nhiệm trong `LICENSE` (source & wheel) và tài liệu phân phối (`README.md`). |
| `packages/cotulenh/common` | **BSD-2-Clause** (`package.json`, `README.md`) | Port phần hằng số quân cờ, `INITIAL_BOARD_FEN`, `ErrorCode` và `CotulenhError` dưới cùng điều kiện BSD-2-Clause. |
| `packages/cotulenh/combine-piece` | **`private: true`**, không có file `LICENSE`, `README.md` ghi `Private` | **Không sao chép mã nguồn trực tiếp** (`predefined-stacks.ts`, `PieceStacker`). Cài đặt sạch (clean-room) trong `src/cotulenh/stacking.py` dựa trên luật chồng quân công khai của Cờ Tư Lệnh và tài liệu `TEST_RULES_REFERENCE.md` (nếu cần dùng trực tiếp bảng sinh sẵn, cần xin xác nhận giấy phép từ tác giả gốc). |
| `quick-lru` (dependency ngoài của TS) | — | Thay bằng LRU cache viết bằng `collections.OrderedDict` trong thư viện chuẩn Python. |
| `@cotulenh/common/src/logger.ts` | — | Thay bằng `logging.getLogger("cotulenh")` của thư viện chuẩn Python. |

*(Lưu ý: `@cotulenh/board` dùng `GPL-3.0-or-later` và `apps/cotulenh/app` là `Private`; cả hai nằm ngoài phạm vi port.)*

---

## 2. Ánh xạ file TypeScript sang Module Python

Trong bản TS gốc có nhiều vòng phụ thuộc (circular imports) giữa `cotulenh.ts` và các file `air-defense.ts`, `move-generation.ts`, `move-apply.ts`, `move-session.ts`. Bản Python phá vòng lặp hoàn toàn bằng `Protocol` (trong `types.py` hoặc `TYPE_CHECKING`) để đồ thị import một chiều từ dưới lên trên.

| Thứ tự | File TS gốc (`ref_ts/packages/cotulenh/...`) | Dòng | Module Python đích | Trách nhiệm chính |
| --- | --- | ---: | --- | --- |
| 1 | `common/src/error.ts` | 135 | `src/cotulenh/errors.py` | `ErrorCode(StrEnum)`, `ValidationErrorCategory`, `FenLocation`, `ValidationError`, `ValidationResult`, `CotulenhError` |
| 2 | `common/src/pieces.ts`, `common/src/constants.ts`, `core/src/type.ts` | 315 | `src/cotulenh/types.py` | `Color`, `PieceType`, `Role`, `MoveFlag(IntFlag)`, `Piece`, `InternalMove`, `GameStateMetadata`, `GameOptions`, bảng `SQUARE_MAP` (0x88 trên lưới 16×16), `VALID_SQUARES`, `NAVY_MASK`, `LAND_MASK`, hàm tọa độ & `Protocol` truy cập bàn cờ |
| 3 | Luật chồng quân (dùng bởi `core/src/utils.ts`; TS gọi `combine-piece`) | — | `src/cotulenh/stacking.py` | Bảng luật ghép/tách chồng quân (tối đa 4 quân: Navy, Tank, Engineer, Air Force, Headquarter), `combine_pieces`, `remove_piece_from_stack`, `flatten_piece`, `extract_pieces`, `has_commander`, `clone_piece` |
| 4 | `core/src/utils.ts` (phần SAN/LAN, `addMove`, `printBoard`) | 393 | `src/cotulenh/notation.py` | `make_san_single_piece`, `make_san_piece`, `get_disambiguator`, `stripped_san`, `infer_piece_type`, `move_to_san_lan`, `add_move`, `format_board` |
| 5 | `core/src/air-defense.ts` | 458 | `src/cotulenh/air_defense.py` | Bitboard 132-bit (dùng `int` chuẩn Python), `BASE_AIR_DEFENSE_CONFIG`, `AirDefenseResult(IntEnum)`, `AirForceMovementChecker`, `calculate_air_defense_for_square`, `update_air_defense`, `get_air_defense_influence`, `get_check_air_defense_zone` |
| 6 | `core/src/fen-validation.ts` | 338 | `src/cotulenh/fen.py` | `FenValidationOptions`, `validate_fen_format`, `validate_fen`, hàm parse/serialize chuỗi FEN (kể cả ký hiệu anh hùng `+` và chồng quân `(...)`) |
| 7 | `core/src/move-generation.ts` | 1060 | `src/cotulenh/move_generation.py` | Hướng đi (`ORTHOGONAL_OFFSETS`, `DIAGONAL_OFFSETS`), `PieceMovementConfig`, `BASE_MOVEMENT_CONFIG`, thưởng anh hùng, luật lộ mặt Tư Lệnh (flying general), địa hình/sông/cầu/chéo Hải quân, luật ăn quân (thường, ăn đứng im, cảm tử Không quân, ngư lôi/pháo Hải quân), `generate_moves` / `generate_normal_moves` / `generate_deploy_moves` |
| 8 | `core/src/move-apply.ts` | 576 | `src/cotulenh/move_apply.py` | Command Pattern hoàn tác nguyên tử (`RemovePieceAction`, `PlacePieceAction`, `StateUpdateAction`, `SetHeroicAction`, `LazyAction`), các lớp `MoveCommand` (Normal, Capture, Combination, StayCapture, SuicideCapture, DeployMoveSequence), `create_move_command`, phong cấp anh hùng khi chiếu Tư Lệnh và luật Cận vệ cuối cùng (Last Guard) |
| 9 | `core/src/move-session.ts` | 891 | `src/cotulenh/move_session.py` | `DeployStateView`, `MoveResult`, `CommitResult`, `MoveSession` (quản lý phiên triển khai nhiều bước, hoàn tác cục bộ, tái hợp `recombine`, commit/cancel, biểu diễn trạng thái deploy trong FEN), `handle_move`, `try_recombine` |
| 10 | `core/src/cotulenh.ts` (phần engine chính) | ~1850 | `src/cotulenh/game.py` | Lớp `CoTuLenh`: trạng thái bàn cờ 256 ô, LRU cache nước đi (`OrderedDict`), `load`/`fen`/`clear`, `get`/`put`/`remove`, `moves`/`legal_moves`, lọc nước đi hợp lệ, `get_attackers`, kiểm tra chiếu/chiếu bí/hòa/50 nước/lặp 3 lần/mất Tư Lệnh, `move` (SAN, dict, `InternalMove`), `undo`, phiên deploy, `history`, `board`, trạng thái anh hùng, phòng không |
| 11 | `core/src/cotulenh.ts` (phần PGN, header, comment) | ~500 | `src/cotulenh/pgn.py` | `SEVEN_TAG_ROSTER`, quản lý header/comment, xuất `pgn()` (ngắt dòng, đánh số nước), nhập `load_pgn()` |
| 12 | `core/src/cotulenh.ts` (re-exports) | — | `src/cotulenh/__init__.py` | Public API thống nhất, khai báo `__all__` |

---

## 3. Lộ trình Port cuốn chiếu theo Chặng

Mỗi chặng chỉ được đánh dấu hoàn thành khi: (1) toàn bộ unit test của chặng chạy xanh với `pytest`, (2) `ruff check src tests` không lỗi, và (3) `mypy src` (strict mode) không lỗi.

### Chặng 1 — Nền tảng kiểu dữ liệu, tọa độ, địa hình & lỗi
- **Module**: `errors.py`, `types.py`
- **Đối chiếu TS**: `common/src/error.ts`, `common/src/pieces.ts`, `common/src/constants.ts`, `core/src/type.ts`
- **Nội dung**: Enum màu quân/loại quân/vai trò, bitflag `MoveFlag`, dataclass `Piece`/`InternalMove`/`GameStateMetadata`/`GameOptions`, lưới 0x88 (11×12 trong 16×16), `NAVY_MASK`/`LAND_MASK`, chuyển đổi tọa độ `algebraic`/`parse_square`, bộ mã lỗi `ErrorCode` và `CotulenhError`.
- **Unit test (`tests/test_types.py`, `tests/test_errors.py`)**: Kiểm tra toàn bộ 132 ô hợp lệ, ô biên ngoài bàn cờ, phân vùng biển/hỗn hợp/sông/đất liền, bitmask cờ nước đi, chuyển đổi hai chiều `SQUARE_MAP` ↔ `algebraic`.

### Chặng 2 — Chồng quân (Stacking) & Ký hiệu SAN/LAN
- **Module**: `stacking.py`, `notation.py`
- **Đối chiếu TS**: `core/src/utils.ts`, quy tắc chồng quân trong `TEST_RULES_REFERENCE.md` & hành vi được kiểm chứng bởi `combine-piece/__tests__/*`
- **Nội dung**: Cài đặt sạch quy tắc 5 quân chuyên chở (Navy, Tank, Engineer, Air Force, Headquarter) và thứ tự ưu tiên carrier khi tách quân; toàn bộ hàm SAN/LAN (`make_san_piece`, `get_disambiguator`, `move_to_san_lan`, `stripped_san`, `infer_piece_type`), `format_board`.
- **Unit test (`tests/test_stacking.py`, `tests/test_notation.py`, `tests/helpers.py`)**: Port `utils.test.ts` + toàn bộ tổ hợp hợp lệ/bất hợp lệ của chồng quân + test helper có kiểm tra địa hình và chồng quân tương đương `__tests__/test-helpers.ts`.

### Chặng 3 — Hệ thống Phòng không (Air Defense) & Kiểm tra định dạng FEN
- **Module**: `air_defense.py`, `fen.py`
- **Đối chiếu TS**: `core/src/air-defense.ts`, `core/src/fen-validation.ts`
- **Nội dung**: Bảng bitboard 132-bit tính sẵn vùng phủ theo bán kính $dx^2 + dy^2 \le \text{level}^2$ (Missile 2, Navy 1, Anti-Air 1; +1 khi anh hùng), máy trạng thái `AirForceMovementChecker` (`SAFE_PASS`, `KAMIKAZE`, `DESTROYED`), kiểm tra cú pháp FEN 6 trường / 12 hàng / 11 cột / dấu ngoặc chồng quân / dấu `+`.
- **Unit test (`tests/test_air_defense.py`, `tests/test_fen.py`)**: Port hình học vùng phòng không, đường bay xuyên 1 vùng / nhiều vùng / ra rồi vào lại / Không quân anh hùng, và phần kiểm tra cú pháp trong `fen-validation.test.ts`.

### Chặng 4 — Sinh nước đi (Move Generation)
- **Module**: `move_generation.py`
- **Đối chiếu TS**: `core/src/move-generation.ts`
- **Nội dung**: Cấu hình tầm đi/tầm ăn từng loại quân và biến đổi khi anh hùng, luật lộ mặt Tư Lệnh, địa hình cầu (`f6/f7`, `h6/h7`) cho quân nặng qua sông, chặn đường chéo Hải quân, luật ăn đứng im (stay capture), ngư lôi/pháo Hải quân, lựa chọn ăn thường vs cảm tử của Không quân, sinh nước đi đơn và nước triển khai từ chồng quân.
- **Unit test (`tests/test_move_generation.py`)**: Port `move-generation.test.ts`, kiểm thử ray-casting từng loại quân, sông/cầu, địa hình, stay capture và deploy moves trên board stub.

### Chặng 5 — Thực thi & Hoàn tác nước đi (Move Apply & Promotions)
- **Module**: `move_apply.py`
- **Đối chiếu TS**: `core/src/move-apply.ts`
- **Nội dung**: Các atomic action (`RemovePieceAction`, `PlacePieceAction`, `StateUpdateAction`, `SetHeroicAction`, `LazyAction`), 6 lớp command (`Normal`, `Capture`, `Combination`, `StayCapture`, `SuicideCapture`, `DeployMoveSequence`), hậu kiểm phong cấp anh hùng cho quân đang uy hiếp Tư Lệnh và luật Cận vệ cuối cùng (Last Guard).
- **Unit test (`tests/test_move_apply.py`)**: Port `atomic-move.test.ts` và `remove-stack-action.test.ts`, kiểm tra bất biến `execute()` + `undo()` khôi phục nguyên trạng 100%.

### Chặng 6 — Phiên triển khai quân & Tái hợp (Move Session)
- **Module**: `move_session.py`
- **Đối chiếu TS**: `core/src/move-session.ts`
- **Nội dung**: `MoveResult`, `DeployStateView`, `MoveSession` quản lý triển khai từng quân từ một chồng, tính `remaining`, hoàn tác từng bước trong phiên, nhận diện & thực thi tái hợp (`recombine`), sinh chuỗi trạng thái deploy nối vào FEN, `can_commit`, `commit`, `cancel`.
- **Unit test (`tests/test_move_session.py`)**: Port `move-session.test.ts` và `move-session-process-move.test.ts`.

### Chặng 7 — Engine chính `CoTuLenh`
- **Module**: `game.py`
- **Đối chiếu TS**: `core/src/cotulenh.ts` (phần lõi trừ PGN)
- **Nội dung**: Lắp ghép hoàn chỉnh lớp `CoTuLenh`: quản lý bàn cờ, `load`/`fen`/`clear`, `put`/`get`/`remove`, LRU cache bằng `OrderedDict`, lọc nước đi hợp lệ (không để Tư Lệnh bị chiếu/lộ mặt), `get_attackers`, kiểm tra kết thúc ván đấu (chiếu bí, hòa bế tắc, luật 50 nước, lặp 3 lần, mất Tư Lệnh), phân giải nước đi từ SAN/dict/`InternalMove`, `undo`, API phiên deploy, `history`, `board`, trạng thái anh hùng & phòng không.
- **Unit test**: Port toàn bộ 15 file test tích hợp của `@cotulenh/core`: `cotulenh.test.ts`, `basic-move.test.ts`, `piece-types.test.ts`, `move.test.ts`, `commander_vision.test.ts`, `checkmate.test.ts`, `king-attacked.test.ts`, `get-attackers.test.ts`, `heroic.test.ts`, `last-guard.test.ts`, `combined-stack.test.ts`, `deploy-auto-commit.test.ts`, `deploy-integration.test.ts`, `deploy-undo-fix.test.ts`, `recombine.test.ts`, `san.test.ts`, `air-defense.test.ts` (tích hợp), và phần semantic của `fen-validation.test.ts`.

### Chặng 8 — PGN, Headers, Comments & Public API
- **Module**: `pgn.py`, `__init__.py`
- **Đối chiếu TS**: `core/src/cotulenh.ts` (`SEVEN_TAG_ROSTER`, header/comment, `pgn`, `loadPgn`)
- **Nội dung**: Đọc/ghi PGN chuẩn Cờ Tư Lệnh (Red/Blue thay cho White/Black, hỗ trợ nước deploy, comment theo FEN, header tùy chọn, giới hạn độ rộng dòng), chốt public API export trong `src/cotulenh/__init__.py`.
- **Unit test (`tests/test_pgn.py`)**: Port toàn bộ `pgn.test.ts`.

### Chặng 9 — Differential Testing (TS ↔ Python), Stress Test & Đóng gói PyPI
- **Thành phần**: `scripts/ts_oracle.mjs`, `scripts/diff_test.py`, `tests/test_stress.py`
- **Nội dung**: Chạy đối chiếu tự động giữa `@cotulenh/core` (Node.js) và `cotulenh` (Python), xử lý triệt để mọi sai khác (nếu có), bổ sung regression test, chạy `python -m build` và `twine check dist/*`, rà soát `LICENSE` và `py.typed` trong gói phân phối.

---

## 4. Thiết kế sơ bộ Script Đối chiếu Tự động (Differential Test)

Mục tiêu của bộ đối chiếu là xác minh bản Python khớp 100% hành vi với `@cotulenh/core` trên hàng nghìn thế cờ và chuỗi nước đi mà không cần viết tay từng kỳ vọng.

### 4.1 Kiến trúc giao tiếp Python ↔ Node.js

```text
+------------------------------+      JSONL (stdin)      +-----------------------------+
| scripts/diff_test.py         | ----------------------> | scripts/ts_oracle.mjs       |
| (Python orchestrator)        |                         | (Node.js persistent worker) |
|  - Khởi tạo cotulenh.CoTuLenh| <---------------------- |  - Import @cotulenh/core    |
|  - Sinh chuỗi lệnh / thế cờ  |      JSONL (stdout)     |  - Thực thi lệnh tương ứng  |
|  - So khớp snapshot chuẩn hóa|                         |  - Trả snapshot chuẩn hóa   |
+------------------------------+                         +-----------------------------+
```

- **Worker Node.js chạy bền bỉ (persistent subprocess)**: khởi động 1 lần duy nhất qua `subprocess.Popen(["node", "scripts/ts_oracle.mjs"])`, nhận mỗi dòng một lệnh JSON và trả mỗi dòng một kết quả JSON. Tránh chi phí khởi động Node.js cho từng thế cờ.
- **Điều kiện chạy oracle TS**: build một lần gói `@cotulenh/core` trong `ref_ts/` (qua `corepack pnpm install` và `pnpm --filter @cotulenh/core build` — chỉ dùng khi chạy differential test, hoàn toàn không ảnh hưởng runtime hay unit test thuần Python).

### 4.2 Giao thức lệnh JSONL

Các lệnh tối thiểu mà cả Python driver và `ts_oracle.mjs` đều hỗ trợ:

| Lệnh | Tham số | Tác dụng |
| --- | --- | --- |
| `reset` | `fen?`, `options?` | Tạo ván mới từ `fen` (mặc định `DEFAULT_POSITION`). |
| `snapshot` | — | Xuất toàn bộ trạng thái chuẩn hóa của ván hiện tại. |
| `move` | `san` hoặc `move_obj`, `options?` | Đi một nước và trả về kết quả `MoveResult` chuẩn hóa + trạng thái mới. |
| `undo` | — | Hoàn tác nước/bước deploy gần nhất. |
| `commit` / `cancel` | — | Chốt hoặc hủy phiên deploy đang mở. |
| `pgn_roundtrip` | — | Xuất chuỗi PGN hiện tại, nạp lại vào instance mới và trả `fen` + `history`. |

### 4.3 Cấu trúc Snapshot chuẩn hóa để so khớp

Cả hai phía chuyển đổi trạng thái nội bộ về cùng một schema JSON bất biến trước khi so sánh:

```json
{
  "fen": "<full FEN including deploy suffix>",
  "turn": "r",
  "half_moves": 0,
  "move_number": 1,
  "status": {
    "is_check": false,
    "is_checkmate": false,
    "is_stalemate": false,
    "is_draw": false,
    "is_draw_by_fifty_moves": false,
    "is_threefold_repetition": false,
    "is_commander_captured": false,
    "is_game_over": false
  },
  "board": {
    "e1": {"color": "r", "type": "c", "heroic": false, "carrying": []}
  },
  "air_defense": {
    "r": {"f3": ["e2", "g2"]},
    "b": {}
  },
  "deploy_state": null,
  "legal_moves": [
    {
      "from": "c4",
      "to": "c5",
      "piece": {"color": "r", "type": "i", "heroic": false, "carrying": []},
      "flags": "n",
      "san": "Ic5",
      "lan": "Ic4c5",
      "captured": []
    }
  ]
}
```

Quy tắc chuẩn hóa khi so khớp:
- `legal_moves`: sắp xếp theo khóa tất định `(from, to, piece.type, flags, san, lan)` trước khi so sánh từng phần tử (đảm bảo kiểm tra đầy đủ cả SAN, LAN, cờ `flags`, quân di chuyển, quân bị ăn — không chỉ đếm số lượng).
- `air_defense`: sắp xếp danh sách tọa độ phòng thủ tại mỗi ô và khóa ô theo thứ tự từ điển.
- `board`: chỉ liệt kê các ô có quân (chuẩn hóa `heroic` mặc định `false`, `carrying` mặc định `[]`).

### 4.4 Bốn nhóm kịch bản đối chiếu

1. **Tập thế cờ biên cố định (Fixed Tactical Corpus)**: trích xuất các FEN tiêu biểu từ `__tests__/` gốc bao phủ đủ địa hình sông/cầu, Hải quân đánh ngư lôi/pháo/chéo, Không quân xuyên vùng phòng không (1 vùng, 2 vùng, ra-vào lại, cảm tử, anh hùng), lộ mặt Tư Lệnh, chiếu bí, hòa bế tắc, phong cấp anh hùng và Last Guard.
2. **Đấu ngẫu nhiên có seed (Seeded Fuzz Playouts)**: chạy $N$ ván (mặc định 100 ván × 80 ply) với `random.Random(seed)`, ưu tiên chọn nước ăn quân, stay capture, kết hợp chồng quân và triển khai chồng quân để kích hoạt tối đa nhánh luật hiếm; sau mỗi nước đi đều đối chiếu toàn bộ `snapshot`.
3. **Kiểm tra phiên Deploy, Recombine & Undo**: khi gặp chồng quân có thể triển khai, thực hiện chuỗi bước deploy một phần → kiểm tra `legal_moves` trong phiên → thử `recombine` → `undo` từng bước → `cancel` hoặc `commit`, so khớp `snapshot` và kiểm tra `undo()` khôi phục đúng `fen` trước khi đi.
4. **Perft độ sâu thấp & PGN Round-Trip**: so khớp tổng số nút lá perft độ sâu 1–3 trên các thế cờ chọn lọc, và chạy `pgn_roundtrip` cuối mỗi ván fuzz để đối chiếu parser/serializer PGN.

### 4.5 Báo cáo sai khác và tái lập tối thiểu

Khi phát hiện sai khác đầu tiên ở bất kỳ trường nào:
- Dừng ngay kịch bản đó và in ra: `seed`, `start_fen`, danh sách nước đi dẫn tới trạng thái lỗi, tên trường lệch (`fen`, `legal_moves` thiếu/thừa, `status`, `air_defense`, `board`), và diff chi tiết TS vs Python.
- Lưu reproducer dưới dạng JSON tối giản để chuyển trực tiếp thành unit test hồi quy trong `tests/`.
