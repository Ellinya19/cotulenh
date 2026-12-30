# cotulenh

Pure-Python game engine for CoTuLenh (Commander Chess), ported from [`@cotulenh/core`](https://github.com/mnoyd/cotulenh-monorepo/tree/main/packages/cotulenh/core).

## Design Constraints

- Python 3.11+ standard library only (zero external runtime dependencies).
- Pythonic API using `snake_case`, `Enum`, `dataclass`, and full static type annotations (`py.typed`).
- Rule parity verified against the upstream TypeScript engine via unit tests and differential testing.

## Status

Phase 0 (project setup and porting plan) is complete. Core game logic will be ported incrementally according to [PORT_PLAN.md](./PORT_PLAN.md).

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check src tests
mypy src
```

## License and Attribution

The upstream `@cotulenh/core` and `@cotulenh/common` packages are licensed under **BSD-2-Clause** (Copyright (c) 2025, Hoang Manh; adapted from `chess.js` by Jeff Hlywa). Include the upstream BSD-2-Clause copyright notice, conditions, and disclaimer in `LICENSE` and distributed documentation before publishing to PyPI.
