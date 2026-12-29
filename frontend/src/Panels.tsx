import { useState, type ReactNode } from 'react'
import {
  Activity,
  ArrowUpRight,
  Bell,
  CalendarClock,
  ChartNoAxesCombined,
  Radio,
  ShieldCheck,
  Target,
  Wallet,
} from 'lucide-react'
import { PriceChart } from './Charts'
import {
  date,
  equity,
  fmt,
  missed,
  pretty,
  signed,
  tone,
  type Context,
  type Forecast,
  type Breakout,
  type Snapshot,
} from './data'

export function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="row">
      <span>{name}</span>
      <strong>{children}</strong>
    </div>
  )
}
export function Stat({ label, value, tag = '' }: { label: string; value: ReactNode; tag?: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <b className={tag}>{value}</b>
    </div>
  )
}
export function Status({ label }: { label?: string }) {
  const text = pretty(label)
  const state = ['Active', 'Current', 'Heartbeat recent', 'Exit only verified', 'Live'].includes(text)
    ? 'good'
    : ['Delivery failed', 'Stale', 'Exit only unverified', 'Heartbeat stale or missing'].includes(text)
      ? 'bad'
      : text === 'Scheduled'
        ? ''
        : 'warn'
  return <span className={'badge ' + state}>{text}</span>
}
export function Heading({ children, link }: { children: ReactNode; link?: string }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <h2>{children}</h2>
      {link && (
        <a className="icon" href={'#' + link} aria-label={'Open ' + link}>
          <ArrowUpRight />
        </a>
      )}
    </div>
  )
}
export function Table({ heads, rows }: { heads: string[]; rows: ReactNode[][] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((x, j) => (
                <td key={j}>{x}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
function ForecastPanel({ f }: { f?: Forecast | null }) {
  const [error, setError] = useState(false)
  if (!f)
    return (
      <article className="panel">
        <h2>Volatility forecast</h2>
        <Empty>Forecast snapshot unavailable</Empty>
      </article>
    )
  const pairs = f.horizons.map((h) =>
    error
      ? [h.review?.model_rmse_bp, h.review?.benchmark_rmse_bp]
      : [h.latest_model_bp / 100, h.latest_benchmark_bp / 100],
  )
  const max = Math.max(0.001, ...pairs.flat().map((n) => n || 0))
  return (
    <article className="panel flex flex-col">
      <Heading link="signals">
        <ChartNoAxesCombined />
        Volatility forecast
      </Heading>
      <p className="muted mt-2">
        {f.collector_state === 'STALE' ? 'Stale · ' : ''}
        {error ? 'First 30 days · RMSE in basis points' : 'Start · ' + date(f.latest_start) + ' UTC'}
      </p>
      <div className="seg wide mt-5">
        <button aria-pressed={!error} onClick={() => setError(false)}>
          Forecast
        </button>
        <button aria-pressed={error} onClick={() => setError(true)}>
          Accuracy
        </button>
      </div>
      <div className="legend">
        <span>Model</span>
        <span>Rolling average</span>
      </div>
      <div className="flex flex-1 flex-col justify-around gap-4">
        {pairs.map((pair, i) => (
          <div key={i} className="forecastPair">
            <strong>{f.horizons[i].hours}h</strong>
            <div className="flex flex-col gap-1">
              {pair.map((v, j) => (
                <div key={j} className="flex items-center gap-3">
                  <div className="track">
                    <div className={j ? 'violet' : ''} style={{ width: ((v || 0) * 100) / max + '%' }} />
                  </div>
                  <b>
                    {fmt(v)}
                    {!error && '%'}
                  </b>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
      <p className="note">
        {error
          ? 'Lower error is better. Missing values indicate no completed outcomes.'
          : 'Expected size of the price move in either direction, measured from the starting open.'}
      </p>
    </article>
  )
}
function OverviewCards({ data, market, live, monitor }: Context) {
  const p = data?.paper,
    b = data?.breakout,
    f = data?.forecast
  const eq = p && equity(p, market, live)
  return (
    <div className="three">
      <article className="panel">
        <Heading link="portfolio">
          <Wallet />
          Paper account
        </Heading>
        {p && eq ? (
          <>
            <div className="big">
              {fmt(eq.value)} <small>USDT equity</small>
            </div>
            <Row name="Drawdown vs. peak cash">{signed(eq.dd)}</Row>
            <Row name="Open positions">{p.positions.length}</Row>
          </>
        ) : (
          <Empty>Paper account unavailable</Empty>
        )}
      </article>
      <article className="panel">
        <Heading link="signals">
          <Target />
          Daily breakout
        </Heading>
        {b ? (
          <>
            <div className="big">
              {b.recent.length ? pretty(b.recent[0].decision) : 'Awaiting first check'}
            </div>
            <Row name="Next start">{date(b.next_start)} UTC</Row>
            <Row name="Pending outcomes">{b.pending}</Row>
          </>
        ) : (
          <Empty>No readable signal log</Empty>
        )}
      </article>
      <article className="panel">
        <Heading link="system">
          <Activity />
          System health
        </Heading>
        <div className="mt-4">
          <Row name={'Volatility' + (f && missed(f) ? ' · ' + missed(f) + ' missed' : '')}>
            <Status label={f?.collector_state} />
          </Row>
          <Row name="Breakout collector">
            <Status label={b?.status} />
          </Row>
          <Row name="Paper monitor">
            <Status label={monitor?.monitor_state} />
          </Row>
        </div>
      </article>
    </div>
  )
}
export function Overview(ctx: Context) {
  const m = ctx.market,
    price = m?.bars.at(-1)?.[4],
    prior = m?.bars.at(-25)?.[4]
  const diff = price && prior ? (price / prior - 1) * 100 : null
  const last = m?.bars.slice(-24)
  return (
    <>
      <section className="ticker">
        <div className="flex items-center gap-3">
          <div className="coin">₿</div>
          <div>
            <h1>BTC/USDT</h1>
            <span className="muted">Binance · Perpetual</span>
          </div>
        </div>
        <div className="quote">
          <div className="flex gap-3 items-center">
            <strong>{fmt(price)}</strong>
            <span className={'chip ' + tone(diff ?? 0)}>{signed(diff)}</span>
          </div>
          <div id="source" className="muted">
            <span className={'dot ' + (ctx.live ? 'gain' : 'amber')} />
            {m
              ? (ctx.live
                  ? m.source === 'stream'
                    ? 'Streaming'
                    : 'Polling'
                  : m.source === 'cache'
                    ? 'Cached close'
                    : 'Last quote') +
                ' · ' +
                (ctx.live ? new Date(m.as_of).toISOString().slice(11, 19) : date(m.as_of)) +
                ' UTC'
              : 'Waiting for candles'}
          </div>
        </div>
        <Stat label="24h high" value={last ? fmt(Math.max(...last.map((p) => p[2]))) : '—'} />
        <Stat label="24h low" value={last ? fmt(Math.min(...last.map((p) => p[3]))) : '—'} />
        <Stat label="Market regime" value={m?.trend ?? '—'} />
        <Stat label="ADX (14)" value={fmt(m?.adx, 1)} />
      </section>
      <div className="lead">
        {m ? (
          <PriceChart market={m} />
        ) : (
          <article className="panel min-h-96 grid place-items-center">
            <Empty>BTC/USDT candles unavailable</Empty>
          </article>
        )}
        <ForecastPanel f={ctx.data?.forecast} />
      </div>
      <OverviewCards {...ctx} />
    </>
  )
}
export function Signals({ data }: { data: Snapshot | null }) {
  const b = data?.breakout,
    f = data?.forecast
  return (
    <>
      <article className="panel">
        <Heading>
          <Radio />
          Daily signal log
        </Heading>
        {b ? (
          <>
            <div className="metrics">
              <Stat
                label="Latest decision"
                value={b.recent.length ? pretty(b.recent[0].decision) : 'Awaiting first check'}
              />
              <Stat label="Next start · UTC" value={date(b.next_start)} />
              <Stat label="Pending outcomes" value={b.pending} />
              <Stat label="Next outcome · UTC" value={date(b.next_outcome)} />
            </div>
            <SignalLog b={b} />
          </>
        ) : (
          <Empty>Signal log unavailable</Empty>
        )}
      </article>
      <article className="panel">
        <Heading>
          <CalendarClock />
          Prospective forecast accuracy
        </Heading>
        {f ? (
          <>
            <p className="muted mt-3">
              {f.review_starts} of {f.review.scheduled_starts} scheduled starts recorded · First review
              ends {date(f.review.last_outcome)} UTC
            </p>
            <Table
              heads={[
                'Horizon',
                'Scored in review',
                'Pending overall',
                'Model RMSE (bp)',
                'Rolling RMSE (bp)',
                'Error reduction',
              ]}
              rows={f.horizons.map((h) => [
                h.hours + 'h',
                h.review?.n ?? 0,
                h.pending,
                fmt(h.review?.model_rmse_bp),
                fmt(h.review?.benchmark_rmse_bp),
                signed(h.review?.gain_pct),
              ])}
            />
            <p className="note">
              Lower RMSE means smaller forecast errors. The comparison uses completed moves only. A short
              record gives limited evidence of future accuracy.
            </p>
          </>
        ) : (
          <Empty>Forecast review unavailable</Empty>
        )}
      </article>
    </>
  )
}
function SignalLog({ b }: { b: Breakout }) {
  return b.recent.length ? (
    <Table
      heads={['Start · UTC', 'Direction', 'Outcome', 'Net with stop (bp)']}
      rows={b.recent.map((r) => [date(r.start), pretty(r.decision), pretty(r.state), fmt(r.net)])}
    />
  ) : (
    <Empty>No decisions issued yet. Daily checks run before 01:00 UTC.</Empty>
  )
}
export function System({ data, monitor, market, live }: Context) {
  const f = data?.forecast,
    b = data?.breakout,
    p = data?.paper
  return (
    <>
      <div className="three">
        <article className="panel">
          <h2>
            <ChartNoAxesCombined />
            Volatility collector
          </h2>
          <Row name="State">
            <Status label={f?.collector_state} />
          </Row>
          <Row name="Prices through · UTC">{date(f?.prices_through)}</Row>
          <Row name="Recorded starts">{f?.starts ?? '—'}</Row>
          <Row name="Missed starts">{f ? missed(f) : '—'}</Row>
          <Row name="Next outcome · UTC">{date(f?.next_outcome)}</Row>
        </article>
        <article className="panel">
          <h2>
            <Target />
            Breakout collector
          </h2>
          <Row name="State">
            <Status label={b?.status} />
          </Row>
          <Row name="Recorded days">{b?.total ?? '—'}</Row>
          <Row name="Missed days">{b?.missed ?? '—'}</Row>
          <Row name="Pending">{b?.pending ?? '—'}</Row>
          <Row name="Completed">{b?.completed ?? '—'}</Row>
        </article>
        <article className="panel">
          <h2>
            <ShieldCheck />
            Paper monitor
          </h2>
          <Row name="State">
            <Status label={monitor?.monitor_state} />
          </Row>
          <Row name="Heartbeat age">
            {monitor?.heartbeat_age_seconds != null ? fmt(monitor.heartbeat_age_seconds, 0) + ' s' : '—'}
          </Row>
          <Row name="Saved risk day">{p?.risk_day ?? '—'}</Row>
          <Row name="Risk day current">{monitor ? (monitor.risk_day_current ? 'Yes' : 'No') : '—'}</Row>
          <Row name="Daily lock">{p ? (p.locked ? 'Locked' : 'Unlocked') : '—'}</Row>
        </article>
      </div>
      <article className="panel" id="desktop-alerts">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h2>
            <Bell />
            Desktop alerts
          </h2>
          <Status label={data?.alerts?.status} />
        </div>
        <p className="muted mt-2">Breakout signals · Daily risk limits · Monitor outages and recovery</p>
        {data?.alerts ? (
          <>
            <Row name="Last check · UTC">
              {new Date(data.alerts.checked_at).toISOString().slice(0, 19).replace('T', ' ')}
            </Row>
            {data.alerts.status === 'DELIVERY_FAILED' && (
              <p className="alert">
                The desktop did not accept an alert. Active alerts will be retried.
              </p>
            )}
            {data.alerts.status === 'OFFLINE' && (
              <p className="alert">The desktop alert service has stopped reporting.</p>
            )}
            {data.alerts.history.length ? (
              <Table
                heads={['Sent · UTC', 'Event', 'Message']}
                rows={data.alerts.history.map((item) => [date(item.at), item.title, item.body])}
              />
            ) : (
              <p className="note">No desktop alerts recorded yet.</p>
            )}
          </>
        ) : (
          <p className="note">No desktop alert service detected. Dashboard alerts remain available.</p>
        )}
      </article>
      <article className="panel">
        <h2>
          <Activity />
          Market data
        </h2>
        <div className="metrics">
          <Stat
            label="Source"
            value={
              !market
                ? 'Unavailable'
                : live
                  ? market.source === 'stream'
                    ? 'Binance WebSocket'
                    : 'Binance REST'
                  : market.source === 'cache'
                    ? 'Cached'
                    : 'Last quote'
            }
          />
          <Stat label="Price update · UTC" value={date(market?.as_of)} />
          <Stat label="EMA direction" value={market?.direction ?? '—'} />
          <Stat label="Volatility" value={pretty(market?.volatility)} />
        </div>
        <p className="muted">
          The regime uses completed hourly candles through {date(market?.regime_at)} UTC. Collector
          states reflect saved data and deadlines.
        </p>
      </article>
    </>
  )
}
