export type Bar = [number, number, number, number, number]
export type Market = {
  bars: Bar[]
  volume: (number | null)[]
  as_of: string
  source: 'live' | 'cache' | 'stream' | 'last'
  adx: number
  trend: string
  direction: string
  volatility: string
  regime_at: string
}
type Comparison = {
  n: number
  model_rmse_bp: number
  benchmark_rmse_bp: number
  gain_pct: number | null
}
type Horizon = {
  hours: number
  latest_model_bp: number
  latest_benchmark_bp: number
  pending: number
  review: Comparison | null
}
export type Forecast = {
  collector_state: string
  latest_start: string
  prices_through: string
  next_outcome: string | null
  missed_starts: number
  trailing_missing_starts: number
  starts: number
  review_starts: number
  review: { scheduled_starts: number; last_outcome: string }
  horizons: Horizon[]
}
export type Breakout = {
  status: string
  missed: number
  pending: number
  total: number
  completed: number
  next_start: string
  next_outcome: string | null
  recent: { start: string; decision: string; net: number | null; state: string }[]
}
export type Paper = {
  cash: number
  cash_peak: number
  risk_day: string
  risk_floor: number
  locked: boolean
  transactions: number
  positions: { side: string; entry: number; quantity: number; stop: number }[]
}
export type Monitor = {
  monitor_state: string
  heartbeat_age_seconds: number | null
  risk_day_current: boolean
  requires_attention: boolean
}
export const policies = {
  original: 'Original sizing',
  half: 'Half size',
  drawdown: 'Drawdown only',
  rolling: 'Rolling volatility',
  adaptive: 'Adaptive model',
}
export type Policy = keyof typeof policies
export type Snapshot = {
  alerts: {
    status: 'ACTIVE' | 'OFFLINE' | 'DELIVERY_FAILED'
    checked_at: string
    history: { at: string; title: string; body: string }[]
  } | null
  as_of: string
  forecast: Forecast | null
  breakout: Breakout | null
  paper: Paper | null
  performance:
    | {
        policy: Policy
        window: string
        final_cash: number
        return_pct: number
        max_drawdown_pct: number
        trades: number
        wins: number
        blocked: number
        stops: number
      }[]
    | null
}
export type Trade = {
  entry: number
  exit: number
  side: string
  quantity: number
  fill: number
  stop: number
  close: number
  reason: string
  pnl: number
}
export type Replay = {
  trades: Trade[]
  curve: [number, number, number, number][]
  monthly: [string, number][]
  fees: number
  funding: number
  return_pct: number
  max_drawdown_pct: number
  wins: number
  final_cash: number
  sharpe: number | null
  profit_factor: number | null
}
export type Quote = {
  fill: number
  quantity: number
  notional: number
  loss: number
  limit: number
  fee: number
  leverage_cap: number
}
export type Context = {
  data: Snapshot | null
  market: Market | null
  monitor: Monitor | null
  live: boolean
}

export const fmt = (x: number | null | undefined, d = 2) =>
  x != null && Number.isFinite(x)
    ? x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
    : '—'
export const signed = (n: number | null | undefined, suffix = '%') =>
  n == null ? '—' : (n > 0 ? '+' : '') + fmt(n) + suffix
export const pretty = (s?: string | null) =>
  s ? s[0].toUpperCase() + s.slice(1).replaceAll('_', ' ').toLowerCase() : 'Unavailable'
export const date = (d: string | number | null | undefined, year = false) =>
  d == null
    ? '—'
    : new Date(d).toLocaleString('en-US', {
        timeZone: 'UTC',
        day: 'numeric',
        month: 'short',
        ...(year ? { year: 'numeric' } : { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
      })
export const tone = (v: number) => (v > 0 ? 'gain' : v < 0 ? 'loss' : '')
export const missed = (f: Forecast) => f.missed_starts + f.trailing_missing_starts
export function equity(p: Paper, market: Market | null, live: boolean) {
  const price = live ? market?.bars.at(-1)?.[4] : null
  const pnl =
    p.positions.length && !price
      ? null
      : p.positions.reduce(
          (v, t) => v + (price! - t.entry) * t.quantity * (t.side === 'long' ? 1 : -1),
          0,
        )
  const value = pnl == null ? null : p.cash + pnl
  return {
    value,
    pnl,
    dd: value == null || !p.cash_peak ? null : Math.min(0, 100 * (value / p.cash_peak - 1)),
  }
}
export async function request<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: 'no-store', signal: signal ?? AbortSignal.timeout(30000) })
  if (!response.ok) throw Error('Data unavailable')
  return response.json()
}
