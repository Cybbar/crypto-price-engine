import { useState, useEffect, useRef, useCallback } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  Bell,
  ChartCandlestick,
  FlaskConical,
  Radio,
  RefreshCw,
  Server,
  Wallet,
} from 'lucide-react'
import {
  request,
  pretty,
  date,
  missed,
  type Market,
  type Snapshot,
  type Monitor,
  type Context,
} from './data'
import { Overview, Signals, System } from './Panels'
import { Portfolio, Lab } from './Lab'
import { applyTick, selectSnapshot, staleAfter, subscribe } from './stream'
import './style.css'

const pages = [
  { id: 'overview', title: 'Overview', icon: ChartCandlestick, render: Overview },
  { id: 'portfolio', title: 'Portfolio', icon: Wallet, render: Portfolio },
  { id: 'lab', title: 'Strategy lab', icon: FlaskConical, render: Lab },
  { id: 'signals', title: 'Signals', icon: Radio, render: Signals },
  { id: 'system', title: 'System', icon: Server, render: System },
]
function currentPage() {
  return (
    pages.find((p) => location.hash === '#' + p.id) ??
    (location.hash === '#research' ? pages[2] : pages[0])
  )
}
function Alerts({ data, monitor, market, live }: Context) {
  const [open, setOpen] = useState(false)
  const node = useRef<HTMLDivElement>(null)
  const items: [string, string][] = []
  const b = data?.breakout,
    f = data?.forecast,
    latest = b?.recent[0]
  if (!live)
    items.push([
      'overview',
      market ? 'Live quote unavailable. Showing the last recorded price.' : 'Waiting for market prices.',
    ])
  if (
    !monitor ||
    monitor.requires_attention ||
    ['OFFLINE', 'HEARTBEAT_STALE_OR_MISSING'].includes(monitor.monitor_state)
  )
    items.push(['system', 'Paper monitor · ' + pretty(monitor?.monitor_state)])
  if (monitor && !monitor.risk_day_current)
    items.push(['portfolio', 'The saved paper risk day needs review.'])
  else if (data?.paper?.locked) items.push(['portfolio', 'Paper account daily lock is active.'])
  if (!f || f.collector_state === 'STALE' || missed(f))
    items.push([
      'system',
      f
        ? 'Forecasts · ' + pretty(f.collector_state) + ' · ' + missed(f) + ' missed'
        : 'Forecast snapshot unavailable.',
    ])
  if (!b || b.missed)
    items.push(['system', b ? 'Missed daily checks · ' + b.missed : 'Daily checks unavailable.'])
  if (latest && ['LONG', 'SHORT'].includes(latest.decision))
    items.push([
      'signals',
      pretty(latest.decision) + ' breakout · ' + date(latest.start) + ' UTC · ' + pretty(latest.state),
    ])
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      if (!node.current?.contains(event.target as Node)) setOpen(false)
    }
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [])
  return (
    <div className="relative" ref={node}>
      <button className="icon" aria-label="Alerts" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Bell />
        {(items.length > 0 || (data?.alerts && data.alerts.status !== 'ACTIVE')) && <i />}
      </button>
      {open && (
        <div className="popover alerts">
          <h2>Alerts</h2>
          <a
            className="flex items-center justify-between gap-2"
            href="#system"
            onClick={() => setOpen(false)}
          >
            Desktop alerts{' '}
            <span className={'badge ' + (data?.alerts?.status === 'ACTIVE' ? 'good' : 'warn')}>
              {pretty(data?.alerts?.status)}
            </span>
          </a>
          {!items.length && <p>No active market or account alerts</p>}
          {items.map(([page, line], i) => (
            <a key={i} href={'#' + page} onClick={() => setOpen(false)}>
              {line}
            </a>
          ))}
        </div>
      )}
    </div>
  )
}
function App() {
  const [page, setPage] = useState(currentPage)
  const [interval, setIntervalSeconds] = useState(15)
  const [now, setNow] = useState(Date.now)
  const [data, setData] = useState<Snapshot | null>(null)
  const [market, setMarket] = useState<Market | null>(null)
  const [monitor, setMonitor] = useState<Monitor | null>(null)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const [feedError, setFeedError] = useState(false)
  const active = useRef<AbortController | null>(null)
  const latestMarket = useRef<Market | null>(null)
  useEffect(() => {
    latestMarket.current = market
  }, [market])
  const refresh = useCallback(async (forceMarket = false) => {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
    setBusy(true)
    const previous = latestMarket.current
    const streaming =
      previous?.source === 'stream' &&
      Date.now() - Date.parse(previous.as_of) < staleAfter &&
      previous.bars.at(-1)?.[0] === Math.floor(Date.now() / 3600000) * 3600
    await Promise.all([
      request<Snapshot>('/dashboard-data', signal)
        .then((d) => {
          setData(d)
          setFailed(false)
        })
        .catch(() => {
          setData(null)
          setFailed(true)
        }),
      request<Monitor>('/monitor-status', signal)
        .then(setMonitor)
        .catch(() => setMonitor(null)),
      streaming && !forceMarket
        ? null
        : request<Market>('/market-data', signal)
            .then((d) => {
              setMarket((old) => selectSnapshot(old, d))
              setFeedError(false)
            })
            .catch(() => setFeedError(true)),
    ])
    active.current = null
    setBusy(false)
  }, [])
  useEffect(() => {
    const navigate = () => {
      setPage(currentPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    request<Market>('/market-data?cached=true')
      .then((d) => setMarket((old) => old ?? d))
      .catch(() => {})
    refresh()
    const clock = window.setInterval(() => setNow(Date.now()), 1000)
    return () => {
      clearInterval(clock)
      active.current?.abort()
      window.removeEventListener('hashchange', navigate)
    }
  }, [refresh])
  useEffect(() => {
    if (!interval) return
    const update = () => {
      if (!document.hidden) refresh()
    }
    const timer = window.setInterval(update, interval * 1000)
    document.addEventListener('visibilitychange', update)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', update)
    }
  }, [interval, refresh])
  const enabled = interval > 0
  useEffect(() => {
    const disconnect = () =>
      setMarket((old) => (old?.source === 'stream' ? { ...old, source: 'last' } : old))
    if (!enabled) {
      disconnect()
      return
    }
    let requestedHour = 0
    return subscribe(
      (tick) => {
        const last = latestMarket.current?.bars.at(-1)
        if (last && last[0] < tick.bar[0] && requestedHour !== tick.bar[0]) {
          requestedHour = tick.bar[0]
          refresh(true)
        }
        setMarket((old) => applyTick(old, tick))
      },
      () => {
        if (latestMarket.current?.source === 'stream') {
          disconnect()
          refresh(true)
        }
      },
    )
  }, [enabled, refresh])
  const age = market ? Math.abs(now - Date.parse(market.as_of)) : Infinity
  const live =
    market?.source === 'stream'
      ? enabled && age < staleAfter
      : !feedError && market?.source === 'live' && age < 65000
  const ctx = { market, live, data, monitor }
  return (
    <>
      <header>
        <div className="wrap bar">
          <a className="brand" href="#overview">
            <Activity />
            Price Engine
          </a>
          <nav>
            {pages.map((p) => (
              <a key={p.id} href={'#' + p.id} aria-current={p === page ? 'page' : undefined}>
                <p.icon />
                {p.title}
              </a>
            ))}
          </nav>
          <div className="tools flex items-center gap-4">
            <span className="paper">Paper mode</span>
            <time>{new Date(now).toISOString().slice(11, 19)} UTC</time>
            <Alerts {...ctx} />
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="flex items-center justify-between gap-2">
          <div className="eyebrow">{page.id === 'overview' ? 'Market overview' : page.title}</div>
          <div className="refresh flex items-center gap-2">
            <select
              aria-label="Auto refresh"
              value={interval}
              onChange={(e) => setIntervalSeconds(+e.target.value)}
            >
              {[15, 30, 60, 0].map((n) => (
                <option key={n} value={n}>
                  {n ? 'Auto · ' + n + 's' : 'Paused'}
                </option>
              ))}
            </select>
            <button className="icon" title="Refresh now" disabled={busy} onClick={() => refresh(true)}>
              <RefreshCw className={busy ? 'animate-spin' : ''} />
            </button>
          </div>
        </div>
        {failed && (
          <p role="alert" className="alert">
            Dashboard snapshot unavailable. Check the API connection and refresh.
          </p>
        )}
        <page.render {...ctx} />
        <footer className="flex justify-between gap-3 flex-wrap">
          <span>BTC/USDT · Paper research only · No exchange orders</span>
          <a href="/static/licenses.txt">Open source licenses</a>
          <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
            TradingView Lightweight Charts™ © 2025 TradingView, Inc.
          </a>
        </footer>
      </main>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
