import type { Bar, Market } from './data'

const hour = 3_600_000
export const staleAfter = 10_000
const endpoint = 'wss://fstream.binance.com/market/ws/btcusdt@kline_1h'
type Tick = { at: number; bar: Bar; volume: number }

export function parseTick(message: string, now = Date.now()): Tick | null {
  if (typeof message !== 'string' || message.length > 4096) return null
  let event
  try {
    event = JSON.parse(message)
  } catch {
    return null
  }
  const k = event?.k
  if (event?.e !== 'kline' || event.s !== 'BTCUSDT' || k?.s !== event.s || k.i !== '1h') return null
  const at = event.E
  if (
    !Number.isSafeInteger(at) ||
    at > now + 2000 ||
    now - at >= staleAfter ||
    k.t !== Math.floor(now / hour) * hour ||
    at < k.t ||
    k.T !== k.t + hour - 1
  )
    return null
  const values = [k.o, k.h, k.l, k.c, k.v]
  if (!values.every((v) => typeof v === 'string' && /^\d+(\.\d+)?$/.test(v) && Number.isFinite(+v)))
    return null
  const [open, high, low, close, volume] = values.map(Number)
  if (low <= 0 || low > Math.min(open, close) || high < Math.max(open, close)) return null
  return { at, bar: [k.t / 1000, open, high, low, close], volume }
}

// A REST snapshot supplies all closed candles and the regime. Never bridge a gap
// with an unconfirmed close, even when the next streamed price looks current.
export function applyTick(m: Market | null, tick: Tick): Market | null {
  if (!m || tick.at <= Date.parse(m.as_of)) return m
  const last = m.bars.at(-1)
  const [time, open, high, low] = tick.bar
  if (
    !last ||
    last[0] !== time ||
    open !== last[1] ||
    high < last[2] ||
    low > last[3] ||
    tick.volume < (m.volume.at(-1) ?? 0)
  )
    return m
  return {
    ...m,
    source: 'stream',
    as_of: new Date(tick.at).toISOString(),
    bars: [...m.bars.slice(0, -1), tick.bar],
    volume: [...m.volume.slice(0, -1), tick.volume],
  }
}

export function selectSnapshot(old: Market | null, next: Market, now = Date.now()) {
  if (
    old?.source === 'stream' &&
    now - Date.parse(old.as_of) < staleAfter &&
    old.bars.at(-1)?.[0] === Math.floor(now / hour) * 3600
  )
    return old
  if (old && Date.parse(next.as_of) < Date.parse(old.as_of)) return old
  return next
}

export function subscribe(onTick: (tick: Tick) => void, onGap: () => void) {
  let socket: WebSocket | null = null
  let timer: number
  let delay = 1000
  let latest = 0
  function close() {
    window.clearTimeout(timer)
    if (socket) {
      socket.onclose = socket.onerror = socket.onmessage = null
      socket.close()
      socket = null
    }
  }
  function retry() {
    close()
    onGap()
    timer = window.setTimeout(connect, delay)
    delay = Math.min(delay * 2, 30000)
  }
  function connect() {
    if (document.hidden) return
    try {
      socket = new WebSocket(endpoint)
    } catch {
      retry()
      return
    }
    socket.onerror = socket.onclose = retry
    timer = window.setTimeout(retry, 15000)
    socket.onmessage = ({ data }) => {
      const tick = parseTick(data)
      if (!tick || tick.at <= latest) return
      latest = tick.at
      delay = 1000
      window.clearTimeout(timer)
      timer = window.setTimeout(retry, staleAfter)
      onTick(tick)
    }
  }
  function visibility() {
    close()
    if (!document.hidden) connect()
  }
  document.addEventListener('visibilitychange', visibility)
  connect()
  return () => {
    document.removeEventListener('visibilitychange', visibility)
    close()
  }
}
