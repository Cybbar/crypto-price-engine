import assert from 'node:assert/strict'
import test from 'node:test'
import { applyTick, parseTick, selectSnapshot, subscribe } from '../src/stream.ts'

const start = Date.UTC(2026, 11, 28, 13)
const now = start + 100000
const symbol = 'BTCUSDT'
const wire = {
  e: 'kline',
  E: now,
  s: symbol,
  k: {
    s: symbol,
    i: '1h',
    t: start,
    T: start + 3599999,
    o: '100',
    l: '98',
    h: '104',
    c: '101.5',
    v: '3.5',
  },
}
const read = (overrides = {}) => parseTick(JSON.stringify({ ...wire, ...overrides }), now)
const snapshot = {
  source: 'live',
  bars: [
    [start / 1000 - 3600, 100, 100, 99, 100],
    [start / 1000, 100, 103, 99, 102],
  ],
  volume: [1, 3],
  as_of: new Date(now - 1000).toISOString(),
  adx: 22,
}

test('hourly stream updates the open bar and cumulative volume without changing closed indicators', () => {
  const next = applyTick(snapshot, read())
  assert.deepEqual(next.bars.at(-1), [start / 1000, 100, 104, 98, 101.5])
  assert.equal(next.bars[0], snapshot.bars[0])
  assert.deepEqual(next.volume, [1, 3.5])
  assert.deepEqual(snapshot.volume, [1, 3])
  assert.equal(next.adx, 22)
  assert.equal(next.source, 'stream')
  assert.equal(applyTick(next, read({ E: now - 1 })), next)
  assert.equal(selectSnapshot(next, snapshot, now), next)
  const fresh = { ...snapshot, as_of: new Date(now + 12000).toISOString() }
  assert.equal(selectSnapshot(next, fresh, now + 12000), fresh)
})
test('reject invalid, delayed and unrelated messages', () => {
  assert.equal(parseTick('not json'), null)
  for (const override of [
    { E: now - 10000 },
    { E: now + 3000 },
    { s: 'ETHUSDT' },
    { e: 'trade' },
    { k: null },
  ])
    assert.equal(read(override), null)
  for (const override of [
    { i: '1m' },
    { s: 'ETHUSDT' },
    { v: '-1' },
    { l: '0' },
    { c: '110' },
    { o: 'NaN' },
    { h: null },
    { T: start },
    { t: start - 3600000 },
  ])
    assert.equal(read({ k: { ...wire.k, ...override } }), null)
})
test('refuse regressions, mismatched opens, and missing hours until REST resynchronizes', () => {
  for (const override of [{ v: '2' }, { h: '102' }, { o: '101' }, { l: '100' }])
    assert.equal(applyTick(snapshot, read({ k: { ...wire.k, ...override } })), snapshot)
  const tick = read()
  assert.equal(
    applyTick(snapshot, { ...tick, bar: [start / 1000 + 3600, ...tick.bar.slice(1)] }),
    snapshot,
  )
})
test('disconnect triggers fallback and retries, pause releases sockets and timers', () => {
  const timers = new Map()
  let listen,
    current,
    gaps = 0
  globalThis.window = {
    setTimeout: (callback, ms) => {
      timers.set(callback, ms)
      return callback
    },
    clearTimeout: (id) => timers.delete(id),
  }
  globalThis.document = {
    hidden: false,
    addEventListener: (_, cb) => {
      listen = cb
    },
    removeEventListener: () => {
      listen = null
    },
  }
  globalThis.WebSocket = class {
    constructor() {
      current = this
    }
    close() {
      this.closed = true
    }
  }
  try {
    const stop = subscribe(
      () => {},
      () => {
        gaps++
      },
    )
    current.onclose()
    assert.equal(gaps, 1)
    assert.deepEqual([...timers.values()], [1000])
    const retry = [...timers.keys()][0]
    timers.delete(retry)
    retry()
    document.hidden = true
    listen()
    assert.ok(current.closed)
    assert.equal(timers.size, 0)
    document.hidden = false
    listen()
    assert.equal(timers.size, 1)
    stop()
    assert.ok(current.closed)
    assert.equal(timers.size, 0)
    assert.equal(listen, null)
  } finally {
    delete globalThis.document
    delete globalThis.window
    delete globalThis.WebSocket
  }
})
