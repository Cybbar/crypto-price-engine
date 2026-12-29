import { useEffect, useRef, useState, useMemo } from 'react'
import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type UTCTimestamp,
  type Time,
  type SeriesMarker,
} from 'lightweight-charts'
import { CandlestickChart, ChartSpline, Expand, Minimize2, RotateCcw, Settings2 } from 'lucide-react'
import type { Market, Replay } from './data'
import { date, fmt, tone } from './data'
import { candles, indicators, type Candle } from './indicators'

const green = '#57dfae',
  red = '#ff746f',
  lime = '#bbf676',
  violet = '#af96ff',
  gold = '#ffc468'
const utc = (n: number) => n as UTCTimestamp
function build(el: HTMLDivElement, intraday: boolean) {
  return createChart(el, {
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: '#13171e' },
      textColor: '#9aa5b7',
      fontFamily: 'Arial',
      fontSize: 11,
    },
    grid: { vertLines: { color: '#20262f' }, horzLines: { color: '#252b35', style: LineStyle.Dashed } },
    timeScale: {
      borderColor: '#2a313c',
      timeVisible: intraday,
      secondsVisible: false,
      minBarSpacing: 0.05,
      rightBarStaysOnScroll: true,
    },
    rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.08, bottom: 0.2 } },
    crosshair: {
      mode: CrosshairMode.Normal,
      vertLine: { labelBackgroundColor: '#3c4959' },
      horzLine: { labelBackgroundColor: '#3c4959' },
    },
    handleScroll: { vertTouchDrag: false },
    localization: { locale: 'en-US' },
  })
}
function area(color: string) {
  return { lineColor: color, topColor: color + '42', bottomColor: color + '00', lineWidth: 2 as const }
}
export function PriceChart({ market }: { market: Market }) {
  const [interval, setInterval] = useState(1)
  const [days, setDays] = useState(7)
  const [line, setLine] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [menu, setMenu] = useState(false)
  const [options, setOptions] = useState({ EMA: true, Volume: true, RSI: false, ATR: false })
  const [hover, setHover] = useState<number | null>(null)
  const container = useRef<HTMLDivElement>(null)
  const chart = useRef<ReturnType<typeof build> | null>(null)
  const view = useRef<{ interval: number; from: number; to: number } | null>(null)
  const bars = useMemo(() => candles(market, interval), [market, interval])
  const technical = useMemo(() => indicators(bars), [bars])
  type Update = (bar: Candle, point: (typeof technical)[number]) => void
  const updates = useRef<Update[]>([])
  // Stream updates retain the first bar object. A fresh snapshot replaces it.
  const history = market.bars[0]
  const vol = options.Volume && bars.some((b) => b.volume != null)
  function reset() {
    view.current = null
    chart.current?.timeScale().setVisibleLogicalRange({
      from: Math.max(0, bars.length - (days * 24) / interval) - 0.5,
      to: bars.length + 1.5,
    })
  }
  useEffect(() => {
    if (!container.current || !bars.length) return
    const c = build(container.current!, interval < 24)
    chart.current = c
    const prices = line
      ? c.addSeries(AreaSeries, area(lime))
      : c.addSeries(CandlestickSeries, {
          borderVisible: false,
          upColor: green,
          downColor: red,
          wickUpColor: green,
          wickDownColor: red,
        })
    const pricePoint = (b: Candle) => ({
      time: utc(b.t),
      value: b.close,
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
    })
    prices.setData(bars.map(pricePoint))
    updates.current = [(b) => prices.update(pricePoint(b))]
    if (vol) {
      const volume = c.addSeries(HistogramSeries, {
        priceScaleId: 'volume',
        priceFormat: { type: 'volume' },
        lastValueVisible: false,
        priceLineVisible: false,
      })
      volume.priceScale().applyOptions({ scaleMargins: { top: 0.83, bottom: 0 } })
      const volumePoint = (b: Candle) => ({
        time: utc(b.t),
        value: b.volume!,
        color: b.open <= b.close ? '#3fbe973f' : '#e970704f',
      })
      volume.setData(bars.filter((b) => b.volume != null).map(volumePoint))
      updates.current.push((b) => {
        if (b.volume != null) volume.update(volumePoint(b))
      })
    }
    function add(key: 'fast' | 'slow' | 'rsi' | 'atr', period: number, color: string, pane: number) {
      if (technical.length < period) return
      const s = c.addSeries(
        LineSeries,
        {
          color,
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        },
        pane,
      )
      s.setData(technical.slice(period - 1).map((p) => ({ time: utc(p.t), value: p[key] })))
      updates.current.push((_, p) => s.update({ time: utc(p.t), value: p[key] }))
      if (pane) c.panes()[pane].setHeight(74)
    }
    if (options.EMA) {
      add('fast', 20, gold, 0)
      add('slow', 50, violet, 0)
    }
    if (options.RSI) add('rsi', 15, violet, 1)
    if (options.ATR) add('atr', 14, gold, options.RSI ? 2 : 1)
    c.subscribeCrosshairMove((e) => setHover(e.time ? bars.findIndex((b) => b.t === e.time) : null))
    if (view.current?.interval === interval) c.timeScale().setVisibleLogicalRange(view.current)
    else reset()
    return () => {
      const range = c.timeScale().getVisibleLogicalRange()
      view.current = range ? { interval, ...range } : null
      updates.current = []
      chart.current = null
      c.remove()
    }
  }, [history, interval, line, options, vol])
  useEffect(() => {
    if (market.source !== 'stream' || !bars.length) return
    for (const update of updates.current) update(bars.at(-1)!, technical.at(-1)!)
  }, [market.source, bars, technical])
  useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setExpanded(false)
        setMenu(false)
      }
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [])
  const i = hover != null && bars[hover] ? hover : bars.length - 1
  const b: Candle = bars[i],
    ta = technical[i]
  return (
    <article className={'panel chartPanel ' + (expanded ? 'expanded' : '')}>
      <div className="toolbar flex flex-wrap items-center gap-2">
        <div className="seg">
          {[1, 4, 24].map((n) => (
            <button
              key={n}
              aria-pressed={n === interval}
              onClick={() => {
                if (n === interval) {
                  reset()
                  return
                }
                setInterval(n)
                setDays(n === 1 ? 7 : 30)
                setHover(null)
              }}
            >
              {n === 24 ? '1D' : n + 'H'}
            </button>
          ))}
        </div>
        <div className="seg">
          <button title="Candlesticks" aria-pressed={!line} onClick={() => setLine(false)}>
            <CandlestickChart />
          </button>
          <button title="Area chart" aria-pressed={line} onClick={() => setLine(true)}>
            <ChartSpline />
          </button>
        </div>
        <div className="relative">
          <button className="btn" aria-expanded={menu} onClick={() => setMenu(!menu)}>
            <Settings2 />
            Indicators
          </button>
          {menu && (
            <div className="popover">
              {(Object.keys(options) as (keyof typeof options)[]).map((k) => (
                <label key={k}>
                  <input
                    type="checkbox"
                    checked={options[k]}
                    onChange={() => setOptions({ ...options, [k]: !options[k] })}
                  />
                  {k === 'EMA' ? 'EMA 20 / 50' : k === 'Volume' ? k : k + ' 14'}
                </label>
              ))}
              <button className="btn w-full" onClick={() => setMenu(false)}>
                Done
              </button>
            </div>
          )}
        </div>
        <button className="icon ml-auto" title="Reset zoom" onClick={reset}>
          <RotateCcw />
        </button>
        <button
          className="icon"
          title={expanded ? 'Exit expanded view' : 'Expand chart'}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <Minimize2 /> : <Expand />}
        </button>
      </div>
      {b && (
        <div className="readout flex flex-wrap items-center gap-x-3 gap-y-1">
          {hover != null && <span>{date(b.t * 1000)}</span>}
          {(['open', 'high', 'low', 'close'] as const).map((k) => (
            <span key={k}>
              {k[0].toUpperCase()} <b className={tone(b.close - b.open)}>{fmt(b[k], 1)}</b>
            </span>
          ))}
          {options.Volume && (
            <span>
              Vol <b>{fmt(b.volume, 0)}</b>
            </span>
          )}
        </div>
      )}
      {ta && (
        <div className="readout indicators flex flex-wrap gap-x-4">
          {options.EMA && (
            <>
              <span style={{ color: gold }}>EMA 20 · {i >= 19 ? fmt(ta.fast, 1) : '—'}</span>
              <span style={{ color: violet }}>EMA 50 · {i >= 49 ? fmt(ta.slow, 1) : '—'}</span>
            </>
          )}
          {options.RSI && <span>RSI · {i >= 14 ? fmt(ta.rsi) : '—'}</span>}
          {options.ATR && <span>ATR · {i >= 13 ? fmt(ta.atr) : '—'}</span>}
        </div>
      )}
      <div
        ref={container}
        className="plot"
        role="img"
        aria-label="BTC/USDT price. Arrow keys inspect bars."
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault()
            setHover(Math.max(0, Math.min(bars.length - 1, i + (e.key === 'ArrowLeft' ? -1 : 1))))
          }
        }}
        onBlur={() => setHover(null)}
      />
      <div className="chartFoot flex items-center gap-2">
        <span>Range</span>
        {[1, 7, 30]
          .filter((d) => (d * 24) / interval >= 6)
          .map((n) => (
            <button
              key={n}
              aria-pressed={n === days}
              onClick={() => {
                setDays(n)
                chart.current?.timeScale().setVisibleLogicalRange({
                  from: Math.max(0, bars.length - (n * 24) / interval) - 0.5,
                  to: bars.length + 1.5,
                })
              }}
            >
              {n}D
            </button>
          ))}
        <span className="ml-auto">
          UTC · {market.source === 'cache' ? 'Saved candles' : 'Binance Futures'}
        </span>
      </div>
    </article>
  )
}

export function EquityChart({ result }: { result: Replay }) {
  const [mode, setMode] = useState('Equity')
  const [markers, setMarkers] = useState(false)
  const container = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const c = build(container.current!, false)
    const pts = result.curve
    if (mode === 'Daily P&L') {
      const hist = c.addSeries(HistogramSeries)
      hist.setData(pts.map(([t, , , v]) => ({ time: utc(t), value: v, color: v < 0 ? red : green })))
    } else {
      const equity = c.addSeries(AreaSeries, area(mode === 'Equity' ? lime : red))
      equity.setData(pts.map(([t, v, d]) => ({ time: utc(t), value: mode === 'Equity' ? v : d })))
      if (markers) {
        const items: SeriesMarker<Time>[] = []
        for (const t of result.trades) {
          items.push({
            time: utc(Math.floor(t.entry / 86400) * 86400),
            position: 'belowBar',
            color: t.side === 'long' ? green : gold,
            shape: 'arrowUp',
          })
          items.push({
            time: utc(Math.floor(t.exit / 86400) * 86400),
            position: 'aboveBar',
            color: t.pnl < 0 ? red : violet,
            shape: 'arrowDown',
          })
        }
        createSeriesMarkers(equity, items)
      }
    }
    const fit = () => c.timeScale().fitContent()
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(container.current!)
    return () => {
      observer.disconnect()
      c.remove()
    }
  }, [mode, markers, result])
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="seg">
          {['Equity', 'Drawdown', 'Daily P&L'].map((m) => (
            <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
              {m}
            </button>
          ))}
        </div>
        {mode !== 'Daily P&L' && (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={markers} onChange={() => setMarkers(!markers)} />
            Entry & exit markers
          </label>
        )}
      </div>
      <div ref={container} className="h-72 mt-5" />
      <p className="muted mt-2">
        Daily closes · {mode === 'Drawdown' ? 'Drawdown from daily peaks (%)' : 'USDT'}
        {markers && mode !== 'Daily P&L' ? ' · ↑ Entry   ↓ Exit' : ''}
      </p>
    </>
  )
}
