import readline from 'node:readline'
import { CoTuLenh, DEFAULT_POSITION } from '../ref_ts/packages/cotulenh/core/dist/cotulenh.js'

function serializePiece(piece) {
  if (!piece) return null
  return {
    color: piece.color,
    type: piece.type,
    heroic: Boolean(piece.heroic),
    carrying: (piece.carrying || []).map(serializePiece),
  }
}

function cmpStr(a, b) {
  return a < b ? -1 : a > b ? 1 : 0
}

function serializeMoveResult(m) {
  let to
  if (m.to instanceof Map) {
    to = Object.fromEntries(
      Array.from(m.to.entries())
        .sort(([a], [b]) => cmpStr(a, b))
        .map(([k, v]) => [k, serializePiece(v)]),
    )
  } else {
    to = m.to
  }
  return {
    color: m.color,
    from: m.from,
    to,
    piece: serializePiece(m.piece),
    flags: m.flags,
    san: m.san || '',
    lan: m.lan || '',
    completed: Boolean(m.completed),
    captured: (m.captured || []).map(serializePiece),
  }
}

function serializeAirDefense(game) {
  const influence = game.getAirDefenseInfluence()
  const out = {}
  for (const color of ['r', 'b']) {
    const side = influence[color]
    const entries = Array.from(side.entries())
      .map(([sq, defenders]) => [sq, [...defenders].sort(cmpStr)])
      .sort(([a], [b]) => cmpStr(a, b))
    out[color] = Object.fromEntries(entries)
  }
  return out
}

function serializeBoard(game) {
  const out = {}
  const rows = game.board()
  for (const row of rows) {
    for (const cell of row) {
      if (cell) {
        out[cell.square] = serializePiece(game.get(cell.square))
      }
    }
  }
  return Object.fromEntries(Object.entries(out).sort(([a], [b]) => cmpStr(a, b)))
}

function serializeDeployState(game) {
  const view = game.getDeployState()
  if (!view) return null
  return {
    stack_square: view.stackSquare,
    turn: view.turn,
    original_piece: serializePiece(view.originalPiece),
    moved_pieces: view.movedPieces.map(serializePiece),
    remaining_pieces: view.remainingPieces.map(serializePiece),
    stay_piece: serializePiece(view.stayPiece),
    can_commit: Boolean(view.canCommit),
    is_complete: Boolean(view.isComplete),
  }
}

function snapshot(game) {
  const verboseMoves = game.moves({ verbose: true })
  const legalMoves = verboseMoves.map(serializeMoveResult).sort((a, b) => {
    const ka = `${a.from}|${JSON.stringify(a.to)}|${a.piece.type}|${a.flags}|${a.san}|${a.lan}`
    const kb = `${b.from}|${JSON.stringify(b.to)}|${b.piece.type}|${b.flags}|${b.san}|${b.lan}`
    return cmpStr(ka, kb)
  })

  return {
    fen: game.fen(),
    turn: game.turn(),
    half_moves: game.halfMoves(),
    move_number: game.moveNumber(),
    status: {
      is_check: game.isCheck(),
      is_checkmate: game.isCheckmate(),
      is_stalemate: game.isStalemate(),
      is_draw: game.isDraw(),
      is_draw_by_fifty_moves: game.isDrawByFiftyMoves(),
      is_threefold_repetition: game.isThreefoldRepetition(),
      is_commander_captured: game.isCommanderCaptured(),
      is_game_over: game.isGameOver(),
    },
    board: serializeBoard(game),
    air_defense: serializeAirDefense(game),
    deploy_state: serializeDeployState(game),
    legal_moves: legalMoves,
  }
}

function perft(game, depth) {
  if (depth === 0) return 1
  const moves = game.moves({ verbose: true })
  if (depth === 1) return moves.length
  let total = 0
  for (const m of moves) {
    const res = game.move({
      from: m.from,
      to: m.to,
      piece: m.piece.type,
      stay: m.isStayCapture,
      deploy: m.isDeploy,
    })
    if (res && !res.completed) {
      // Partial deploy: cancel session for single-ply perft branching
      game.cancelSession()
      total += 1
      continue
    }
    total += perft(game, depth - 1)
    game.undo()
  }
  return total
}

let game = new CoTuLenh(DEFAULT_POSITION)

const rl = readline.createInterface({
  input: process.stdin,
  crlfDelay: Infinity,
})

rl.on('line', (line) => {
  if (!line.trim()) return
  try {
    const req = JSON.parse(line)
    let data
    switch (req.cmd) {
      case 'reset': {
        game = new CoTuLenh(req.fen ?? DEFAULT_POSITION, req.options ?? {})
        data = snapshot(game)
        break
      }
      case 'snapshot': {
        data = snapshot(game)
        break
      }
      case 'move': {
        const res = game.move(req.move, req.options ?? {})
        data = {
          result: res ? serializeMoveResult(res) : null,
          snapshot: snapshot(game),
        }
        break
      }
      case 'undo': {
        game.undo()
        data = snapshot(game)
        break
      }
      case 'commit': {
        const res = game.commitSession()
        data = {
          success: res.success,
          result: res.result ? serializeMoveResult(res.result) : null,
          snapshot: snapshot(game),
        }
        break
      }
      case 'cancel': {
        game.cancelSession()
        data = snapshot(game)
        break
      }
      case 'perft': {
        game = new CoTuLenh(req.fen ?? DEFAULT_POSITION)
        data = { nodes: perft(game, req.depth) }
        break
      }
      case 'pgn_export': {
        data = { pgn: game.pgn() }
        break
      }
      case 'pgn_roundtrip': {
        const pgn = game.pgn()
        const clone = new CoTuLenh()
        clone.loadPgn(pgn)
        data = {
          pgn,
          fen: clone.fen(),
          history: clone.history(),
        }
        break
      }
      default:
        throw new Error(`Unknown command: ${req.cmd}`)
    }
    process.stdout.write(JSON.stringify({ ok: true, data }) + '\n')
  } catch (err) {
    process.stdout.write(
      JSON.stringify({ ok: false, error: err instanceof Error ? err.message : String(err) }) + '\n',
    )
  }
})
