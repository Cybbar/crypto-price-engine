import assert from 'node:assert/strict'
import test from 'node:test'
import { candles, indicators } from '../src/indicators.ts'
import { equity } from '../src/data.ts'

test('4H aggregation skips a partial first bucket and preserves missing volume', () => {
  const bars = Array.from({ length: 7 }, (_, i) => [(i + 3) * 3600, 100 + i, 103 + i, 99 + i, 101 + i])
  const result = candles({ bars, volume: [10, 1, 2, 3, 4, null, 5] }, 4)
  assert.deepEqual(result, [
    { t: 14400, open: 101, high: 107, low: 100, close: 105, volume: 10 },
    { t: 28800, open: 105, high: 109, low: 104, close: 107, volume: null },
  ])
})
test('Wilder smoothing handles flat prices and an upward gap', () => {
  const bars = Array.from({ length: 16 }, (_, i) => ({ t: i, close: 100, low: 99, high: 101 }))
  bars[15] = { t: 15, close: 110, high: 111, low: 109 }
  const values = indicators(bars)
  assert.equal(values[14].rsi, 50)
  assert.ok(Math.abs(values[14].atr - 2) < 1e-12)
  assert.equal(values[15].rsi, 100)
  assert.ok(Math.abs(values[15].atr - 37 / 14) < 1e-12)
  assert.equal(values[15].fast, 100 + 20 / 21)
  assert.equal(values[15].slow, 100 + 20 / 51)
})
test('unrealized P&L requires a fresh quote for open positions', () => {
  const account = {
    cash: 1000,
    cash_peak: 1020,
    positions: [{ entry: 110, quantity: 2, side: 'short' }],
  }
  const market = { bars: [[0, 100, 100, 100, 100]] }
  assert.deepEqual(equity(account, market, true), { pnl: 20, value: 1020, dd: 0 })
  assert.deepEqual(equity(account, market, false), { pnl: null, value: null, dd: null })
})
