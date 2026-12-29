import type { Market } from './data'
export function candles(market: Market, hours: number) {
  const bars: {
    t: number
    open: number
    high: number
    low: number
    close: number
    volume: number | null
  }[] = []
  for (const [i, [time, open, high, low, close]] of market.bars.entries()) {
    const t = Math.floor(time / (3600 * hours)) * 3600 * hours
    const vol = market.volume?.[i] ?? null
    const prev = bars.at(-1)
    if (prev?.t === t) {
      prev.high = Math.max(prev.high, high)
      prev.low = Math.min(prev.low, low)
      prev.close = close
      prev.volume = prev.volume == null || vol == null ? null : prev.volume + vol
    } else if (time === t) bars.push({ t, open, high, low, close, volume: vol })
  }
  return bars
}
export type Candle = ReturnType<typeof candles>[number]
export function indicators(bars: Candle[]) {
  let fast = 0,
    slow = 0,
    up = 0,
    down = 0,
    atr = 0
  return bars.map(({ t, close, high, low }, i) => {
    const last = bars[i - 1]?.close ?? close
    fast = i ? fast + (2 / 21) * (close - fast) : close
    slow = i ? slow + (2 / 51) * (close - slow) : close
    const gain = Math.max(close - last, 0),
      loss = Math.max(last - close, 0)
    const tr = Math.max(high, last) - Math.min(low, last)
    up = i <= 14 ? up + gain / 14 : (up * 13 + gain) / 14
    down = i <= 14 ? down + loss / 14 : (down * 13 + loss) / 14
    atr = i < 14 ? atr + tr / 14 : (atr * 13 + tr) / 14
    return { t, fast, slow, rsi: up + down === 0 ? 50 : (100 * up) / (up + down), atr }
  })
}
