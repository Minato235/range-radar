import { useState, type ReactNode } from "react"
import { ArrowRight, LockKeyhole } from "lucide-react"
import { fixed, int, money, routeTo, type Figure } from "@/lib/radar"
import { useLab } from "@/lib/research-lab"
import { Heading, human, labTo, Picker, Plot, SimpleTable } from "./research-lab-shared"
import { Empty, Fold, Loading, Notice } from "./shared"
import { Badge } from "./ui/badge"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { Input } from "./ui/input"

const strategies = {
  range_bounce: "Range support bounce", low_52_day: "52-day low recovery", low_52_week: "52-week low recovery",
}
const plans = [
  ["range_bounce", "Stable zones with independently spaced support and resistance touches", "Prefer 2R; minimum 1.5R net"],
  ["low_52_day", "Repeated support near the prior 52-session low, with a lower-low veto", "2R, 3R, 4R"],
  ["low_52_week", "Repeated support near the prior 252-session low, with a lower-low veto", "2R, 3R, 4R, 5R"],
] as const
const stages = {
  listed: "Historically listed stocks", liquid: "Passed prior 20-session volume gate", complete: "Passed data requirements",
  pattern: "Qualified strategy pattern", entry: "Met entry conditions", risk: "Passed stop and buffered reward-to-risk",
  executed: "Executable trades", outcomes: "Resolved and unresolved outcomes",
}
const patternLabels = { range_bounce: "Range candidates", low_52_day: "52-day low candidates", low_52_week: "52-week low candidates" }
const annualMetrics = {
  stocks_scanned: "Stocks scanned", eligible_stocks: "Eligible stocks", signals: "Signals", executed: "Executed trades",
  wins: "Winning trades", losses: "Losing trades", breakeven: "Breakeven trades", unresolved: "Unresolved positions",
  win_rate: "Win rate", expectancy_r: "Net expectancy in R", expectancy_cash: "Net expectancy in USD", profit_factor: "Profit factor",
  mean_holding_sessions: "Mean holding sessions", costs: "Transaction costs", midyear_open_positions: "Positions carried across a year boundary",
  exposure: "Exposure", max_drawdown: "Maximum drawdown", capital_utilization: "Capital utilization",
} as const
const years = Array.from({ length: 10 }, (_, index) => String(2016 + index))
const verification = { reported: "Reported", reconciled: "Reconciled", summary_only: "Summary-only" }
type Experiment = {
  schema_version: 1; experiment_id: string; title: string; strategy_version: string
  configuration: { strategy: keyof typeof strategies; entry: string; stop_atr: number | null; target_buffer: string | null; planned_r: number | null; details: string }
  manifest: { id: string; source: string; sha256: string; coverage: string }
  period: { partition: "training" | "validation"; start: string; end: string }
  execution_assumptions: string[]; limitations: string[]; verification: keyof typeof verification; annual: Annual[]
}
type Publication = { experiments: Experiment[]; rejected_receipts: number }
type Annual = Record<keyof typeof annualMetrics, number | null> & { year: number; basis: "entry_cohort" | "calendar_realized"; portfolio_model: string | null; opportunity_cost: string | null }
type Funnel = { stage: keyof typeof stages; unit: string; accepted: number | null; excluded: number | null; unresolved: number | null; reasons: Record<string, number> }
type Selection = { date: string; security_id: string; symbol: string; stage: keyof typeof stages; status: string; reason: string }
type TradeRow = { id: string; security_id: string; symbol: string; entry_date: string; status: string; exit_reason: string }
type Zone = { bottom: number; top: number }
type Trade = TradeRow & {
  signal: string; entry: number; stop: number; target: number; atr: number; support: Zone; resistance: Zone | null; touches: string[]
  planned_r: number; exit_date: string | null; exit: number | null; realized_r: number | null; net_pnl: number | null
  holding_sessions: number | null; explanation: string
  candles: { date: string; open: number; high: number; low: number; close: number }[]
}
const unavailable = "Unavailable"
const quantity = (value: number | null) => value == null ? unavailable : int.format(value)
const decimal = (value: number | null, suffix = "") => value == null ? unavailable : fixed(value, 2) + suffix
const currency = (value: number | null) => value == null ? unavailable : money(value)

export function Phase4Milestones() {
  return <Card className="research-panel">
    <Heading title="Phase 4 milestones" />
    <SimpleTable title="Phase 4 milestones" headers={["Phase", "Work", "Status"]} rows={[
      ["4.0", <a className="text-link" href={labTo("history", "4.0")}>Foundation and publication</a>, "Implemented · protocol awaiting approval"],
      ["4.1", <a className="text-link" href={labTo("integrity")}>Daily data readiness</a>, "Audit complete · data gaps open"],
      ["4.2", "2016 scored pilot", "Awaiting authorization"],
      ["4.3", "2017–2020 training", "Planned"],
      ["4.4", "2021–2022 validation", "Previously examined · planned"],
      ["4.5", "2023–2025 final holdout", "Locked"],
    ]} />
  </Card>
}

export function Phase4Readiness() {
  return <Card className="research-panel">
    <div className="lab-split"><Heading title="Daily data readiness" detail="Dynamic US common-stock research · 2015 warm-up" />
      <Badge variant="outline" className="lab-status lab-status-readiness">Broad universe blocked</Badge></div>
    <SimpleTable title="Daily data sources" headers={["Source", "Coverage", "Use and restrictions"]} rows={[
      ["Yahoo · original", "10 US equities and SPY · 2016–2020", "106 saved warm-up sessions per stream. Selected-name controls and engineering checks."],
      ["Yahoo · expanded", "83 admissible / 100 frozen US equities · 2016–2020", "16 unavailable and one quarantined. Retrospective sample, missing historical listings and full low-recovery warm-up."],
      ["Yahoo · validation", "82 complete / 100 frozen equities · 2021–2022", "41,246 of 42,018 eligible symbol-sessions valid in the saved audit. Previously examined partition."],
      ["Broad US security master", "Unavailable", "Requires dated listings and security types, delistings, as-traded volume, raw bars and verified actions."],
    ]} />
    <div className="research-actions"><Button size="sm" variant="outline" asChild><a href={labTo("history", "4.1")}>Read the daily readiness report <ArrowRight size={14} /></a></Button></div>
  </Card>
}

function PlannedComparison() {
  return <Card className="research-panel">
    <Heading title="Planned strategy comparison" detail="Three long-only strategies. The protocol and 2016 pilot are awaiting approval." />
    <SimpleTable title="Planned configurations" headers={["Strategy", "Qualifying behavior", "Entry methods", "ATR stops", "Target buffers", "Reward targets"]}
      rows={plans.map(([id, pattern, reward]) => [strategies[id], pattern, "Direct / confirmed", "0.5× / 1.0× / 1.5× ATR(14)", "10% width / 0.5 ATR", reward])} />
    <p className="research-note">The primary family uses one stop and buffer per strategy. Alternate stops, buffers and higher target levels are planned sensitivities. All targets respect overhead resistance.</p>
    <div className="research-actions"><Button size="sm" variant="outline" asChild><a href={labTo("history", "4.0")}>Read the protocol <ArrowRight size={14} /></a></Button></div>
  </Card>
}

export type Phase4View = "selection" | "comparison" | "annual" | "trade-review"

export function Phase4Research({ view, focus, dark }: { view: Phase4View; focus?: string; dark: boolean }) {
  const catalog = useLab<Publication>("/phase-4")
  const [year, setYear] = useState(years[0])
  const [strategy, setStrategy] = useState("")
  const [selection, setSelection] = useState(focus ?? "")
  const all = catalog.data?.experiments ?? []
  const candidates = all.filter(item => !strategy || item.configuration.strategy === strategy)
  const experiment = candidates.find(item => item.experiment_id === selection) ?? candidates[0]
  const locked = Number(year) >= 2023
  const yearOptions: [string, string][] = years.map(item => [item, Number(item) >= 2023 ? `${item} · locked` : item])
  const annual = (view === "annual")
  const titles = { selection: "Stock selection", comparison: "Strategy comparison", annual: "Annual research results", "trade-review": "Trade visual review" }
  const details = {
    selection: "Follow the eligibility funnel from historical listing through entry, execution and outcome.",
    comparison: "Compare planned rules and configurations from approved results.",
    annual: "Entry cohorts track trades by entry year. Calendar results count realized outcomes by exit year.",
    "trade-review": "Inspect the signal, support touches, execution levels, holding duration and exit from saved trade evidence.",
  }
  return <>
    <Heading title={titles[view]} detail={details[view]} />
    {catalog.pending && <Loading label="Checking approved Phase 4 results" />}
    {catalog.error && <Notice error>{catalog.error}</Notice>}
    {!!catalog.data?.rejected_receipts && <Notice error>Some saved result receipts were excluded because their format, identity or partition did not validate.</Notice>}
    {view === "comparison" ? <>
      <PlannedComparison />
      <Card className="research-panel"><Heading title="Published comparisons" detail="Entry-year cohort metrics shown alongside each approved configuration." />
        <Picker label="Research year" value={year} change={setYear} options={yearOptions} />
        {locked ? <Holdout year={year} /> : all.length ? <SimpleTable title="Published configurations"
          headers={["Experiment", "Strategy", "Entry", "ATR stop", "Buffer", "Planned R", "Trades", "Unresolved", "Expectancy", "Evidence", "Results"]}
          rows={all.map(({ experiment_id, title, configuration: c, verification: evidence, annual }) => {
            const row = annual.find(item => item.year === Number(year) && item.basis === "entry_cohort")
            return [title, strategies[c.strategy], human(c.entry), decimal(c.stop_atr, "×"), c.target_buffer ? human(c.target_buffer) : unavailable,
              decimal(c.planned_r, "R"), quantity(row?.executed ?? null), quantity(row?.unresolved ?? null), decimal(row?.expectancy_r ?? null, "R"),
              verification[evidence], <a className="text-link" href={labTo("annual", experiment_id)}>Annual results</a>]
          })} /> : catalog.data && <NoResults />}
        <div className="research-actions"><a className="text-link" href={routeTo("backtesting", "strategies")}>Historical fixed-horizon comparisons</a></div>
      </Card>
    </> : <>
      <div className="research-filters">
        <Picker label="Research year" value={year} change={setYear} options={yearOptions} />
        <Picker label="Strategy" value={strategy} change={setStrategy} options={[["", "All strategies"], ...Object.entries(strategies)]} />
        {candidates.length > 0 && <Picker label="Published experiment" value={experiment.experiment_id} change={setSelection}
          options={candidates.map(item => [item.experiment_id, item.title])} />}
      </div>
      {locked ? <Holdout year={year} /> : catalog.data && !experiment && <Card className="research-panel">
        {all.length ? <Empty title="No approved results for this strategy">Select a strategy with a published experiment.</Empty> : <NoResults />}
      </Card>}
      {view === "selection" && !locked && <SelectionView key={`${year}/${experiment?.experiment_id}`} year={year} experiment={experiment} />}
      {annual && !locked && <AnnualView year={year} experiment={experiment} />}
      {view === "trade-review" && !locked && <TradeReview key={`${year}/${experiment?.experiment_id}`} year={year} experiment={experiment} dark={dark} />}
      {experiment && !locked && <Receipt experiment={experiment} />}
    </>}
  </>
}

function Holdout({ year }: { year: string }) {
  return <Notice><LockKeyhole size={15} aria-hidden /> <strong>{year} final holdout is locked.</strong> Strategy outcomes require an approved, frozen strategy and portfolio evaluation protocol.</Notice>
}

function NoResults() {
  return <Empty title="No approved Phase 4 results">The 2016 scored pilot is awaiting authorization. Metrics are unavailable until a result is published.</Empty>
}

function Receipt({ experiment }: { experiment: Experiment }) {
  return <Card className="research-panel">
    <div className="lab-split"><Heading title="Result provenance" detail={`${experiment.experiment_id} · ${experiment.strategy_version}`} />
      <Badge variant="outline">{verification[experiment.verification]}</Badge></div>
    <p className="research-note">{experiment.period.start} to {experiment.period.end} · {experiment.period.partition === "validation" ? "Previously examined validation" : "Exploratory training"}</p>
    <Fold title="Manifest, execution assumptions and limitations">
      <p><strong>{experiment.manifest.source}</strong> · {experiment.manifest.id}</p>
      <p className="research-note">{experiment.manifest.coverage}</p><p className="phase4-digest">SHA-256 {experiment.manifest.sha256}</p>
      <p>{experiment.configuration.details}</p>
      <ul className="lab-list">{[...experiment.execution_assumptions, ...experiment.limitations].map((item, index) => <li key={index}>{item}</li>)}</ul>
    </Fold>
  </Card>
}

function resultKey(experiment: Experiment | undefined, resource: string) {
  return experiment && `/phase-4/${encodeURIComponent(experiment.experiment_id)}/${resource}`
}

function SelectionView({ year, experiment }: { year: string; experiment?: Experiment }) {
  const [symbol, setSymbol] = useState("")
  const [status, setStatus] = useState("")
  const [page, setPage] = useState(1)
  const route = resultKey(experiment, "selection")
  const query = useLab<{ rows: Selection[]; total: number; funnel: Funnel[] }>(route ? `${route}?${new URLSearchParams({ year, symbol, status, page: String(page) })}` : null)
  const funnel = query.data?.funnel ?? []
  const formatRows = (stage: keyof typeof stages) => {
    const rows = funnel.filter(row => row.stage === stage)
    const format = (label: string, data: Funnel[]) => data.length ? data.map(row => [label, human(row.unit), quantity(row.accepted),
      quantity(row.excluded), quantity(row.unresolved),
      Object.entries(row.reasons).map(([reason, count]) => `${human(reason)} (${int.format(count)})`).join(", ") || unavailable])
      : [[label, unavailable, unavailable, unavailable, unavailable, unavailable]]
    return stage === "pattern" ? Object.entries(patternLabels).flatMap(([strategy, label]) =>
      format(label, experiment?.configuration.strategy === strategy ? rows : [])) : format(stages[stage], rows)
  }
  return <>
    <Card className="research-panel"><Heading title={`${year} eligibility funnel`} detail="Annual stage totals retain their reported unit. Symbol and status filters apply to details below." />
      {query.pending && <Loading label="Reading saved eligibility" />}{query.error && <Notice error>{query.error}</Notice>}
      <SimpleTable title="Eligibility funnel" headers={["Stage", "Unit", "Passed or resolved", "Excluded", "Unresolved", "Exclusion reasons"]}
        rows={(Object.keys(stages) as (keyof typeof stages)[]).flatMap(formatRows)} /></Card>
    <Card className="research-panel"><Heading title="Selection decisions" />
      <div className="research-filters">
        <label className="research-field"><span>Symbol</span><Input value={symbol} maxLength={24} placeholder="e.g. MSFT" onChange={event => {setSymbol(event.target.value); setPage(1)}} /></label>
        <Picker label="Eligibility status" value={status} change={value => {setStatus(value); setPage(1)}} options={[["", "All statuses"], "accepted", "rejected", "unresolved"]} />
      </div>
      {query.data?.rows.length ? <SimpleTable title="Selection decisions" headers={["Date", "Symbol", "Security ID", "Stage", "Status", "Reason"]}
        rows={query.data.rows.map(row => [row.date, row.symbol, row.security_id, stages[row.stage], human(row.status), row.reason])} />
        : !query.pending && <p className="research-note">{experiment ? "No saved decisions for these filters." : "Row-level decisions are unavailable."}</p>}
      <Pagination page={page} total={query.data?.total} setPage={setPage} />
    </Card>
  </>
}

function annualValue(key: keyof typeof annualMetrics, value: number | null) {
  if (value == null) return unavailable
  if (["win_rate", "exposure", "max_drawdown", "capital_utilization"].includes(key)) return decimal(value * 100, "%")
  if (key === "expectancy_r") return decimal(value, "R")
  if (key === "costs" || key === "expectancy_cash") return currency(value)
  if (key === "profit_factor" || key === "mean_holding_sessions") return decimal(value)
  return quantity(value)
}

function AnnualView({ year, experiment }: { year: string; experiment?: Experiment }) {
  const route = resultKey(experiment, "annual")
  const query = useLab<Annual[]>(route ? `${route}?year=${year}` : null)
  const entry = query.data?.find(row => row.basis === "entry_cohort")
  const calendar = query.data?.find(row => row.basis === "calendar_realized")
  return <Card className="research-panel">
    <Heading title={`${year} results`} detail={Number(year) >= 2021 ? "Previously examined validation partition" : "Exploratory training partition"} />
    {query.pending && <Loading label="Reading saved annual results" />}{query.error && <Notice error>{query.error}</Notice>}
    <SimpleTable title="Annual results by accounting basis" headers={["Metric", "Entry-year cohort", "Calendar-year realized"]}
      rows={(Object.keys(annualMetrics) as (keyof typeof annualMetrics)[]).map(key => [annualMetrics[key], annualValue(key, entry?.[key] ?? null), annualValue(key, calendar?.[key] ?? null)])} />
    <p className="research-note">Portfolio model · {entry?.portfolio_model ?? calendar?.portfolio_model ?? unavailable}</p>
    <p className="research-note">Opportunity cost · {entry?.opportunity_cost ?? calendar?.opportunity_cost ?? unavailable}</p>
  </Card>
}

function Pagination({ page, total, setPage }: { page: number; total?: number; setPage: (page: number) => void }) {
  if (total == null || total <= 25) return null
  return <div className="research-actions">
    <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
    <span className="research-note">Page {page} of {Math.ceil(total / 25)}</span>
    <Button variant="outline" size="sm" disabled={page * 25 >= total} onClick={() => setPage(page + 1)}>Next</Button>
  </div>
}

function TradeReview({ year, experiment, dark }: { year: string; experiment?: Experiment; dark: boolean }) {
  const [symbol, setSymbol] = useState("")
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState("")
  const route = resultKey(experiment, "trades")
  const list = useLab<{ rows: TradeRow[]; total: number }>(route ? `${route}?${new URLSearchParams({ year, symbol, page: String(page) })}` : null)
  const trade = useLab<Trade>(route && selected ? `${route}/${encodeURIComponent(selected)}` : null)
  return <>
    <Card className="research-panel"><Heading title={`${year} trade records`} detail="Filter by entry year and symbol. Rejected opportunities are listed under Stock selection." />
      <label className="research-field"><span>Symbol</span><Input value={symbol} maxLength={24} placeholder="e.g. MSFT" onChange={event => {setSymbol(event.target.value); setPage(1); setSelected("")}} /></label>
      {list.pending && <Loading label="Reading saved trades" />}{(list.error || trade.error) && <Notice error>{list.error || trade.error}</Notice>}
      {list.data?.rows.length ? <SimpleTable title="Published trades" headers={["Symbol", "Entry date", "Status", "Exit reason", "Review"]} rows={list.data.rows.map(row => [
        row.symbol, row.entry_date, human(row.status), row.exit_reason,
        <Button variant="outline" size="sm" onClick={() => setSelected(row.id)} aria-label={`Review ${row.symbol} ${row.entry_date}`}>Review</Button>,
      ])} /> : !list.pending && <p className="research-note">{experiment ? "No saved trades for these filters." : "Phase 4 trade evidence is unavailable."}</p>}
      <Pagination page={page} total={list.data?.total} setPage={setPage} />
      <div className="research-actions"><a className="text-link" href={routeTo("backtesting", "trades")}>Review archived historical trades</a>
        <a className="text-link" href={routeTo("backtesting", "visual")}>Open existing annotated cases</a></div>
    </Card>
    {trade.pending && <Loading label="Reading trade evidence" />}
    {trade.data && <TradeDetail trade={trade.data} dark={dark} experimentId={experiment?.experiment_id ?? ""} />}
  </>
}

function TradeDetail({ trade, dark, experimentId }: { trade: Trade; dark: boolean; experimentId: string }) {
  const prices = trade.candles
  const levels: [string, number, string][] = [["Entry", trade.entry, "#10b981"], ["ATR stop", trade.stop, "#f87171"], ["Buffered target", trade.target, "#60a5fa"]]
  const zones: [Zone | null, string][] = [[trade.support, "rgba(16,185,129,0.15)"], [trade.resistance, "rgba(96,165,250,0.15)"]]
  const markers = [["Entry", trade.entry_date, trade.entry], ...(trade.exit_date ? [["Exit", trade.exit_date, trade.exit]] : [])]
  const chart: Figure = { data: [
    { type: "candlestick", name: "Daily OHLC", x: prices.map(row => row.date), open: prices.map(row => row.open), high: prices.map(row => row.high), low: prices.map(row => row.low), close: prices.map(row => row.close) },
    { type: "scatter", mode: "markers+text", name: "Trades", x: markers.map(row => row[1]), y: markers.map(row => row[2]), text: markers.map(row => row[0]), textposition: "top center", marker: { size: 9 } },
    { type: "scatter", mode: "markers", name: "Prior support touches", x: trade.touches, y: trade.touches.map(() => trade.support.top), marker: { color: "#f59e0b", size: 7 } },
  ], layout: { margin: { l: 55, r: 15, t: 15, b: 55 }, xaxis: { type: "date", rangeslider: { visible: false } }, shapes: [
    ...zones.flatMap(([zone, color]) => zone ? [{ type: "rect", xref: "paper", x0: 0, x1: 1, y0: zone.bottom, y1: zone.top, fillcolor: color, line: { width: 0 }, layer: "below" }] : []),
    ...levels.map(([name, price, color]) => ({ type: "line", name, xref: "paper", x0: 0, x1: 1, y0: price, y1: price, line: { color, dash: "dash" } })),
    { type: "line", name: "Signal", x0: trade.signal, x1: trade.signal, yref: "paper", y0: 0, y1: 1, line: { color: "#94a3b8", dash: "dot" } },
  ] } }
  const band = (zone: Zone | null) => zone ? `${currency(zone.bottom)} to ${currency(zone.top)}` : unavailable
  const details: ReactNode[][] = [
    ["Security ID", trade.security_id], ["Signal", trade.signal], ["Entry", `${trade.entry_date} · ${currency(trade.entry)}`], ["Support", band(trade.support)],
    ["Resistance", band(trade.resistance)], ["Previous support touches", trade.touches.join(", ") || unavailable],
    ["ATR / stop", `${currency(trade.atr)} / ${currency(trade.stop)}`], ["Buffered target", currency(trade.target)],
    ["Planned / realized R", `${decimal(trade.planned_r, "R")} / ${decimal(trade.realized_r, "R")}`],
    ["Exit", trade.exit_date ? `${trade.exit_date} · ${currency(trade.exit)}` : "Unresolved"],
    ["Exit reason", trade.exit_reason], ["Holding sessions", quantity(trade.holding_sessions)], ["Net P/L", currency(trade.net_pnl)],
    ["Selection explanation", trade.explanation],
  ]
  return <Card className="research-panel">
    <Heading title={`${trade.symbol} trade review`} detail={`${trade.signal} signal · ${human(trade.status)}`} />
    {prices.length ? <Plot title={`${trade.symbol} historical trade`} revision={`${experimentId}/${trade.id}`} figure={chart} dark={dark} />
      : <p className="research-note">Candlestick evidence is unavailable for this record.</p>}
    <SimpleTable title="Trade evidence" headers={["Field", "Recorded value"]} rows={details} />
  </Card>
}
