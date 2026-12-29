import { useState, useEffect } from 'react'
import { Calculator, Download, FlaskConical, Play, Wallet } from 'lucide-react'
import {
  type Context,
  type Policy,
  type Replay,
  type Quote,
  policies,
  pretty,
  date,
  fmt,
  signed,
  tone,
  request,
  equity,
} from './data'
import { Table, Row, Heading, Stat, Empty } from './Panels'
import { EquityChart } from './Charts'

type Settings = { window: string; policy: Policy; atr: number; cash: number }
function exportTrades(r: Replay) {
  if (!r.trades.length) return
  const rows = r.trades.map((t) => ({
    ...t,
    entry: new Date(t.entry * 1000).toISOString(),
    exit: new Date(t.exit * 1000).toISOString(),
  }))
  const csv = [Object.keys(rows[0]).join(','), ...rows.map((row) => Object.values(row).join(','))].join(
    '\n',
  )
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
  a.download = 'breakout-trades.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
function Results({ result: r }: { result: Replay }) {
  const [period, setPeriod] = useState('Trades')
  const [page, setPage] = useState(0)
  const [heads, rows]: [string[], (string | number)[][]] =
    period === 'Trades'
      ? [
          [
            'Entry (UTC)',
            'Side',
            'BTC',
            'Entry fill',
            'Stop',
            'Exit (UTC)',
            'Exit fill',
            'Reason',
            'Net USDT',
          ],
          r.trades
            .slice()
            .reverse()
            .map((t) => [
              date(t.entry * 1000, true),
              pretty(t.side),
              t.quantity,
              fmt(t.fill),
              fmt(t.stop),
              date(t.exit * 1000, true),
              fmt(t.close),
              pretty(t.reason),
              signed(t.pnl, ''),
            ]),
        ]
      : period === 'Monthly'
        ? [
            ['Month', 'Net P&L (USDT)'],
            r.monthly
              .slice()
              .reverse()
              .map(([day, v]) => [day, signed(v, '')]),
          ]
        : [
            ['Day (UTC)', 'Closing equity', 'Drawdown', 'Net P&L (USDT)'],
            r.curve
              .slice()
              .reverse()
              .map(([day, value, dd, delta]) => [
                date(day * 1000, true),
                fmt(value),
                signed(dd),
                signed(delta, ''),
              ]),
          ]
  return (
    <>
      <article className="panel">
        <div className="metrics">
          <Stat label="Final USDT" value={fmt(r.final_cash)} />
          <Stat label="Total return" tag={tone(r.return_pct)} value={signed(r.return_pct)} />
          <Stat label="Max drawdown" tag="loss" value={signed(r.max_drawdown_pct)} />
          <Stat
            label="Win rate"
            value={r.trades.length ? fmt((100 * r.wins) / r.trades.length, 1) + '%' : '—'}
          />
          <Stat label="Profit factor" value={fmt(r.profit_factor)} />
          <Stat label="Sharpe ratio" value={fmt(r.sharpe)} />
        </div>
        <EquityChart result={r} />
        <p className="note">
          {r.trades.length} trades · {fmt(r.fees)} USDT fees · {signed(r.funding, ' USDT')} funding.
          Maximum drawdown uses hourly closes. Sharpe uses daily returns and a zero risk-free rate.
        </p>
      </article>
      <article className="panel">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="seg">
            {['Trades', 'Daily', 'Monthly'].map((p) => (
              <button
                key={p}
                aria-pressed={p === period}
                onClick={() => {
                  setPeriod(p)
                  setPage(0)
                }}
              >
                {p}
              </button>
            ))}
          </div>
          <button className="btn" disabled={!r.trades.length} onClick={() => exportTrades(r)}>
            <Download />
            Export trades
          </button>
        </div>
        <Table heads={heads} rows={rows.slice(page * 12, page * 12 + 12)} />
        <div className="flex justify-end gap-3 items-center mt-4">
          <span className="muted">
            {page + 1} / {Math.ceil(rows.length / 12) || 1}
          </span>
          <button className="btn" disabled={!page} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <button
            className="btn"
            disabled={(page + 1) * 12 >= rows.length}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      </article>
    </>
  )
}
export function Lab({ data }: Context) {
  const [settings, setSettings] = useState<Settings>({
    window: 'full',
    policy: 'rolling',
    cash: 1000,
    atr: 2,
  })
  const [applied, setApplied] = useState<Settings | null>(null)
  const [result, setResult] = useState<Replay | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(false)
  const [runs, setRuns] = useState<(Settings & { net: number; dd: number })[]>([])
  const compare = data?.performance?.filter((row) => row.window === settings.window)
  async function run() {
    setLoading(true)
    setError(false)
    try {
      const replay = await request<Replay>(
        '/simulation?' +
          new URLSearchParams({ ...settings, atr: String(settings.atr), cash: String(settings.cash) }),
      )
      setResult(replay)
      setApplied(settings)
      setRuns((prev) =>
        [{ ...settings, net: replay.return_pct, dd: replay.max_drawdown_pct }, ...prev].slice(0, 8),
      )
    } catch {
      setError(true)
    } finally {
      setLoading(false)
    }
  }
  return (
    <>
      <article className="panel">
        <Heading>
          <FlaskConical />
          Confirmed daily breakout
        </Heading>
        <p className="muted mt-2">
          20-day channel · 4H and daily EMA confirmation · 7-day expiry · Historical simulation only
        </p>
        <form
          className="inputs"
          onSubmit={(e) => {
            e.preventDefault()
            run()
          }}
        >
          <label>
            History
            <select
              value={settings.window}
              onChange={(e) => setSettings({ ...settings, window: e.target.value })}
            >
              <option value="full">Mar 2020 – Dec 2026</option>
              <option value="since_2022">Jan 2022 – Dec 2026</option>
            </select>
          </label>
          <label>
            Sizing
            <select
              value={settings.policy}
              onChange={(e) => setSettings({ ...settings, policy: e.target.value as Policy })}
            >
              {Object.entries(policies).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Stop × daily ATR
            <input
              type="number"
              required
              min=".5"
              max="5"
              step=".1"
              defaultValue="2"
              onChange={(e) => setSettings({ ...settings, atr: +e.target.value })}
            />
          </label>
          <label>
            Starting USDT
            <input
              type="number"
              min="100"
              max="1000000"
              required
              defaultValue="1000"
              onChange={(e) => setSettings({ ...settings, cash: +e.target.value })}
            />
          </label>
          <button className="primary" disabled={loading}>
            <Play />
            {loading ? 'Running…' : 'Run backtest'}
          </button>
        </form>
        {error && (
          <p className="alert">Unable to run the replay. Check historical inputs and parameters.</p>
        )}
      </article>
      {result && applied && (
        <>
          <h2>
            {policies[applied.policy]} · {applied.window === 'full' ? '2020' : '2022'}–26 · {applied.atr}
            × ATR · {fmt(applied.cash, 0)} USDT start
          </h2>
          <Results key={JSON.stringify(applied)} result={result} />
        </>
      )}
      {runs.length > 1 && (
        <article className="panel">
          <h2>Recent runs</h2>
          <Table
            heads={['Policy', 'Window', 'ATR', 'Cash', 'Return', 'Drawdown']}
            rows={runs.map((r) => [
              policies[r.policy],
              pretty(r.window),
              r.atr,
              r.cash,
              signed(r.net),
              signed(r.dd),
            ])}
          />
        </article>
      )}
      <article className="panel">
        <h2>Historical comparison</h2>
        <p className="muted mt-2">
          Saved replays · {settings.window === 'full' ? 'March 2020' : 'January 2022'} through December
          2026 · 2× ATR · 1,000 USDT each
        </p>
        {compare?.length ? (
          <Table
            heads={[
              'Sizing policy',
              'Trades',
              'Win rate',
              'Stops',
              'Skipped',
              'Final USDT',
              'Return',
              'Drawdown',
            ]}
            rows={compare.map((r) => [
              policies[r.policy],
              r.trades,
              fmt((100 * r.wins) / r.trades, 1) + '%',
              r.stops,
              r.blocked,
              fmt(r.final_cash),
              <span className={tone(r.return_pct)}>{signed(r.return_pct)}</span>,
              signed(r.max_drawdown_pct),
            ])}
          />
        ) : (
          <Empty>Saved replays unavailable</Empty>
        )}
        <p className="note">
          These histories overlap. The original rule fell short of the minimum sample and uncertainty
          requirements. Exploring settings here does not change the frozen prospective rule.
        </p>
      </article>
    </>
  )
}
function Sizing({ data, market }: Context) {
  const [quote, setQuote] = useState<Quote | null>(null)
  const [message, setMessage] = useState('')
  const [side, setSide] = useState('long')
  const price = market?.bars.at(-1)?.[4]
  return (
    <article className="panel">
      <Heading>
        <Calculator />
        Position sizing calculator
      </Heading>
      <p className="muted mt-2">
        Illustrative only · Both fills include 5 bp slippage and 10 bp fees. Actual losses can exceed the
        stop estimate.
      </p>
      <form
        className="inputs"
        onChange={() => {
          setQuote(null)
          setMessage('')
        }}
        onSubmit={async (e) => {
          e.preventDefault()
          const form = e.currentTarget
          const args = new URLSearchParams(new FormData(form) as unknown as Record<string, string>)
          setMessage('Calculating…')
          try {
            const result = await request<Quote>('/risk-quote?' + args)
            if (
              args.toString() ===
              new URLSearchParams(new FormData(form) as unknown as Record<string, string>).toString()
            ) {
              setQuote(result)
              setMessage('')
            }
          } catch {
            setMessage('Check the stop direction, price and minimum size.')
          }
        }}
      >
        <label>
          Direction
          <select name="side" value={side} onChange={(e) => setSide(e.target.value)}>
            <option value="long">Long</option>
            <option value="short">Short</option>
          </select>
        </label>
        <label>
          Cash (USDT)
          <input
            name="balance"
            type="number"
            defaultValue={data?.paper?.cash || 1000}
            min="1"
            max="100000000"
            step="any"
            required
          />
        </label>
        <label>
          Entry price
          <input
            name="price"
            type="number"
            defaultValue={price}
            min=".01"
            max="100000000"
            step="any"
            required
          />
        </label>
        <label>
          Stop price
          <input
            name="stop"
            type="number"
            min=".01"
            max="100000000"
            step="any"
            placeholder={side === 'long' ? 'Below entry' : 'Above entry'}
            required
          />
        </label>
        <label>
          Risk (%)
          <input name="risk" type="number" defaultValue=".5" min=".01" max=".5" step=".01" required />
        </label>
        <button className="primary">Calculate</button>
      </form>
      {message && (
        <p role="status" className="mt-3">
          {message}
        </p>
      )}
      {quote && (
        <div className="metrics">
          <Stat label="Size (BTC)" value={fmt(quote.quantity, 8)} />
          <Stat label="Notional (USDT)" value={fmt(quote.notional)} />
          <Stat label="Est. loss (USDT)" value={fmt(quote.loss)} />
          <Stat label="Max exposure" value={fmt(quote.leverage_cap) + '×'} />
        </div>
      )}
    </article>
  )
}
export function Portfolio(ctx: Context) {
  const p = ctx.data?.paper
  const [rows, setRows] = useState<string[][] | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    request<{ transactions: { id: string; kind: string; amount: string }[] }>(
      '/transactions',
      controller.signal,
    )
      .then((d) => setRows(d.transactions.map((t) => [t.id, pretty(t.kind), signed(+t.amount, '')])))
      .catch(() => {
        if (!controller.signal.aborted) setRows(null)
      })
    return () => controller.abort()
  }, [p?.transactions])
  const eq = p && equity(p, ctx.market, ctx.live)
  return (
    <>
      <article className="panel">
        <Heading>
          <Wallet />
          Paper portfolio
        </Heading>
        {p && eq ? (
          <>
            <div className="metrics">
              <Stat label="Cash (USDT)" value={fmt(p.cash)} />
              <Stat label="Estimated equity" value={fmt(eq.value)} />
              <Stat label="Unrealized P&L" value={signed(eq.pnl, '')} />
              <Stat label="Peak cash" value={fmt(p.cash_peak)} />
              <Stat label="Drawdown" value={signed(eq.dd)} />
            </div>
            {p.positions.length ? (
              <Table
                heads={['Side', 'Size (BTC)', 'Entry', 'Protective stop', 'Exposure at entry']}
                rows={p.positions.map((t) => [
                  pretty(t.side),
                  t.quantity,
                  fmt(t.entry),
                  fmt(t.stop),
                  fmt(t.entry * t.quantity),
                ])}
              />
            ) : (
              <Row name="Exposure">Flat · No open positions</Row>
            )}
            <p className="note">
              Drawdown uses the highest ledger cash balance. Open position estimates use the live
              contract price. The stop monitor uses mark prices separately.
            </p>
          </>
        ) : (
          <Empty>Paper account unavailable</Empty>
        )}
      </article>
      {p && eq && (
        <article className="panel">
          <h2>Daily risk limits</h2>
          <div className="metrics">
            <Stat label="Saved day · UTC" value={p.risk_day} />
            <Stat label="Daily lock" value={p.locked ? 'Locked' : 'Unlocked'} />
            <Stat label="Saved floor (USDT)" value={fmt(p.risk_floor)} />
            <Stat
              label="Equity above floor (USDT)"
              value={
                ctx.monitor?.risk_day_current &&
                p.risk_day === new Date().toISOString().slice(0, 10) &&
                eq.value != null
                  ? fmt(eq.value - p.risk_floor)
                  : '—'
              }
            />
          </div>
          {(!ctx.monitor?.risk_day_current || p.risk_day !== new Date().toISOString().slice(0, 10)) && (
            <p className="amber">
              The saved risk day is stale or unverified. Today’s remaining limit is unavailable.
            </p>
          )}
        </article>
      )}
      <Sizing {...ctx} />
      <article className="panel">
        <Heading link="lab">Transaction history</Heading>
        {rows?.length ? (
          <Table heads={['Transaction', 'Kind', 'Amount (USDT)']} rows={rows} />
        ) : (
          <Empty>{rows ? 'No paper transactions recorded' : 'Paper ledger unavailable'}</Empty>
        )}
        <p className="note">
          Historical equity, drawdown, daily and monthly P&L, Sharpe ratio and trade records are
          available for simulations in the <a href="#lab">strategy lab</a>.
        </p>
      </article>
    </>
  )
}
