import { ArrowRight, Check, CircleAlert } from "lucide-react"
import { useState } from "react"
import { Empty, Fold, Loading, Notice } from "./shared"
import { Card } from "./ui/card"
import { Button } from "./ui/button"
import { int, money } from "@/lib/radar"
import { artifactUrl, number, tableKey, useLab, type Integrity, type Row, type TableData } from "@/lib/research-lab"
import { baseLayout, count, Heading, human, labTo, percent, Picker, Plot, SimpleTable, Stat, TableExplorer } from "./research-lab-shared"

const archive = "alpaca-intraday-archive/"
const audit = "alpaca-intraday-integrity/"
const widths: [string, string][] = [["15", "15 minutes"], ["60", "Hourly"], ["240", "Four hours"], ["390", "Daily session"]]
const equity = (row: Row) => row.symbol !== "SPY"
const total = (rows: Row[], column: string) => rows.reduce((sum, row) => sum + (number(row[column]) ?? 0), 0)

export function IntegrityStats({ data, tests }: { data: Integrity; tests?: number }) {
  const observed = total(data.coverage, "observed_minutes")
  const expected = total(data.coverage, "expected_minutes")
  return <div className="research-stats">
    <Stat title="Historical minute bars" value={count(observed)} detail="Archived core-session SIP bars" />
    <Stat title="Overall coverage" value={percent(expected ? observed / expected : null, 4)} detail="Across scheduled core minutes" />
    <Stat title="Archived streams" value={count(data.symbols.length)} detail="Original equities and SPY" />
    <Stat title="Stage 1 regression tests" value={count(tests)} detail={tests == null ? "Verification receipt unavailable" : "Passing at the integrity checkpoint"} />
  </div>
}

export function Gate({ data }: { data: Integrity }) {
  return <div className={"lab-gate" + (data.passed ? " lab-gate-pass" : "")}>
    {data.passed ? <Check size={21} aria-hidden /> : <CircleAlert size={21} aria-hidden />}
    <div><strong>{data.passed ? "Stage 1 integrity gate passed" : "Stage 1 integrity gate failed"}</strong>
      <p>{data.restricted ? "Restricted to exploratory, complete-input, price-only research. Expansion remains blocked." : "See the saved audit for the archive decision."}</p>
    </div>
  </div>
}

export function DataIntegrity({ data, tests, dark, restrictedFiles }: { data: Integrity; tests?: number; dark: boolean; restrictedFiles: boolean }) {
  const [cell, setCell] = useState<{ symbol: string; year: string }>()
  const [dataset, setDataset] = useState("stage-1-symbol-year.csv")
  const missing = useLab<TableData>(restrictedFiles ? tableKey(audit + "gap-bands.csv") : null)
  const years = [...new Set(data.coverage.map(row => row.year ?? ""))].sort()
  const coverage = new Map(data.coverage.map(row => [`${row.symbol}/${row.year}`, row]))
  const gapRows = missing.data?.rows ?? []
  const datasets: [string, string][] = [
    ["stage-1-symbol-year.csv", "Symbol-year coverage"], ["stage-1-sessions.csv", "Session-level coverage"],
    ["stage-1-missing.csv", "All classified gaps"], ["stage-1-closures.csv", "Scheduled closures"],
    ...(restrictedFiles ? [["../alpaca-intraday-integrity/synchronized-gaps.csv", "Synchronized gaps"],
      ["../alpaca-intraday-integrity/extended-gaps.csv", "Extended interruptions"],
      ["../alpaca-intraday-integrity/gaps-by-symbol-year.csv", "Unexplained gaps by symbol and year"]] as [string, string][] : []),
  ]
  const path = dataset.startsWith("../") ? dataset.slice(3) : archive + dataset
  return <>
    <Gate data={data} />
    <IntegrityStats data={data} tests={tests} />
    <Card className="research-panel">
      <Heading title="SIP minute coverage" detail="Select a stock and year to inspect its scheduled and observed minutes." />
      <div className="lab-heatmap-key"><span><i /> ≥ 99.5%</span><span><i /> &lt; 99.5%</span><span>Raw scheduled-minute coverage. The gate also checks halts, empty sessions and synchronized gaps.</span></div>
      <SimpleTable title="Minute coverage by stock and year" headers={["Symbol", ...years]} rows={data.symbols.map(symbol => [<strong>{symbol}</strong>, ...years.map(year => {
        const row = coverage.get(`${symbol}/${year}`)
        const value = number(row?.coverage)
        return <button type="button" className="lab-heat-cell" data-low={value != null && value < .995} disabled={!row}
          aria-label={`${symbol} ${year} ${percent(value, 4)}`} aria-pressed={cell?.symbol === symbol && cell.year === year}
          onClick={() => setCell({ symbol, year })}>{percent(value, 2)}</button>
      })])} />
      {cell && <div className="lab-cell-detail" role="status">
        <strong>{cell.symbol} · {cell.year}</strong>
        {(() => { const row = coverage.get(`${cell.symbol}/${cell.year}`); return row && <span>
          {count(number(row.observed_minutes))} of {count(number(row.expected_minutes))} scheduled minutes · {count(number(row.unexplained_minutes))} unexplained · {count(number(row.empty_sessions))} empty sessions
        </span> })()}
      </div>}
      <Fold title="Recorded gate failures"><ul className="lab-list">{data.issues.map(issue => <li key={issue}>{issue}</li>)}</ul></Fold>
    </Card>
    <div className="research-overview-columns">
      <Card className="research-panel">
        <Heading title="Missing-data distribution" detail="Unexplained gaps grouped by the duration of each run." />
        {gapRows.length > 0 && <Plot title="Missing symbol-minutes by run duration" dark={dark} revision="gaps" figure={{ data: [{
          type: "bar", x: gapRows.map(row => row.duration_band), y: gapRows.map(row => number(row.missing_minutes)),
          customdata: gapRows.map(row => row.runs), hovertemplate: "%{x} minutes<br>%{y:,} missing symbol-minutes<br>%{customdata} runs<extra></extra>",
          marker: { color: "#0aa889" },
        }], layout: { ...baseLayout, xaxis: { title: { text: "Gap duration (minutes)" }, type: "category" }, yaxis: { rangemode: "tozero" } } }} />}
        {missing.pending && <Loading label="Loading missing-data distribution" />}
        {missing.error && <Notice error>{missing.error}</Notice>}
        {gapRows.length > 0 && <SimpleTable title="Gap durations" headers={["Minutes", "Runs", "Missing symbol-minutes"]}
          rows={gapRows.map(row => [row.duration_band, count(number(row.runs)), count(number(row.missing_minutes))])} />}
      </Card>
      <Card className="research-panel">
        <Heading title="Corporate-action reconciliation" detail="Dates retain their distinct roles. Cash distributions remain outside modeled returns." />
        {data.dividends.length ? <SimpleTable title="Corporate-action discrepancies" headers={["Symbol", "Ex-date", "Declaration", "Record", "Payment", "Historical cash", "Alpaca cash"]}
          rows={data.dividends.map(item => [<a className="text-link" target="_blank" rel="noreferrer" href={item.rule_or_issuer_source}>{item.symbol}</a>, item.ex_dividend_date,
            item.declaration_date ?? "Unverified", item.record_date, item.payable_date,
            item.cash_rate_historical_basis == null ? "Unverified" : "$" + item.cash_rate_historical_basis, item.alpaca_rates.length ? item.alpaca_rates.map(rate => money(rate)).join(", ") : "Missing"])} />
          : <Empty title="No local reconciliation file">The archived coverage remains available.</Empty>}
        {data.adjusted_bars_verified != null && <p className="research-note">{int.format(data.adjusted_bars_verified)} raw and split-adjusted OHLC bars reconciled.</p>}
        <a className="text-link" href={labTo("history", "3.4B.3A")}>Read the complete investigation <ArrowRight size={14} className="lab-inline" /></a>
      </Card>
    </div>
    <Card className="research-panel">
      <Heading title="Inspect the audit records" />
      <Picker label="Audit dataset" options={datasets} value={dataset} change={setDataset} />
      <TableExplorer key={path} id={path} title={datasets.find(item => item[0] === dataset)?.[1] ?? "Saved audit"} />
      <Button asChild variant="outline" size="sm"><a href={artifactUrl(archive + "stage-1-audit.json")}>Download Stage 1 audit</a></Button>
    </Card>
  </>
}

export function MultiTimeframe({ data, dark, restrictedFiles }: { data: Integrity; dark: boolean; restrictedFiles: boolean }) {
  const [length, setLength] = useState("60")
  const [width, setWidth] = useState("15")
  const [cap, setCap] = useState("5")
  const rows = useLab<TableData>(restrictedFiles ? tableKey(audit + "usable-opportunities.csv", { prior_sessions: length, minutes: width }, 1, 250) : null)
  const paths = useLab<TableData>(restrictedFiles ? tableKey(audit + "potential-path-coverage.csv", { prior_sessions: length, holding_cap: cap }, 1, 250) : null)
  const totals = widths.map(([minutes, label]) => <EligibilityCount key={minutes} minutes={minutes} length={length} title={label} />)
  if (!restrictedFiles) return <Empty title="Eligibility report unavailable">Open the archive reports in Research History.</Empty>
  const chartRows = (rows.data?.rows ?? []).filter(equity)
  const pathRows = (paths.data?.rows ?? []).filter(equity)
  const years = [...new Set(chartRows.map(row => row.year ?? ""))].sort()
  return <>
    <Gate data={data} />
    <div className="lab-section-heading"><Heading title="Eligible multi-timeframe observations" detail="Observed data availability with complete stock and SPY history. No strategy replay was performed." />
      <Picker label="Required prior sessions" options={["40", "60"]} value={length} change={setLength} /></div>
    <div className="research-stats">{totals}</div>
    <Card className="research-panel">
      <div className="lab-section-heading"><Heading title="Eligibility by year" detail="Nominal intraday candles and actual scheduled daily sessions. SPY is used as context." />
        <Picker label="Timeframe" options={widths} value={width} change={setWidth} /></div>
      {rows.pending && <Loading label="Loading eligibility coverage" />}
      {rows.error && <Notice error>{rows.error}</Notice>}
      {years.length > 0 && <>
        <Plot title="Eligible observations by year" dark={dark} revision={`${length}/${width}`} figure={{ data: [{ type: "bar", x: years,
          y: years.map(year => total(chartRows.filter(row => row.year === year), "stock_and_spy_prior_and_current_complete")),
          marker: { color: "#0aa889" }, hovertemplate: "%{x}<br>%{y:,} eligible observations<extra></extra>",
        }], layout: { ...baseLayout, xaxis: { type: "category" }, yaxis: { rangemode: "tozero" } } }} />
        <TableExplorer key={`${length}/${width}`} id={audit + "usable-opportunities.csv"} title="Coverage by stock and year"
          initial={{ prior_sessions: length, minutes: width }} preferred={["symbol", "year", "minutes", "prior_sessions", "nominal_or_daily_slots", "complete_nominal_or_daily", "stock_prior_complete", "stock_and_spy_prior_and_current_complete"]} />
      </>}
    </Card>
    <Card className="research-panel">
      <div className="lab-section-heading"><Heading title="Future path exposure" detail="These diagnostics never determine whether an entry was eligible." />
        <Picker label="Holding window" options={["3", "5", "7", "10", "15", "21"]} value={cap} change={setCap} /></div>
      <div className="research-stats lab-path-stats">
        <Stat title="Eligible openings" value={paths.data ? count(total(pathRows, "eligible_openings")) : "—"} />
        <Stat title="Later interruption" value={paths.data ? count(total(pathRows, "later_interruption_full_cap")) : "—"} />
        <Stat title="Cap beyond archive" value={paths.data ? count(total(pathRows, "archive_right_censored")) : "—"} />
      </div>
      {paths.error && <Notice error>{paths.error}</Notice>}
      <p className="research-note">An accepted entry stays in its ledger after a gap. The resolution protocol retains unresolved outcomes and reports total-loss, adverse-reopen or stop stress, and capped-target scenarios. This study counted possible exposure and has no Stage 1 strategy-position outcomes.</p>
      <p className="research-note">Recorded 2016 warm-up runs from {data.warmup.join(" to ")}. Each replay must also satisfy its full formation and indicator history.</p>
      <TableExplorer key={`${length}/${cap}`} id={audit + "potential-path-coverage.csv"} title="Path exposure by stock and year"
        initial={{ prior_sessions: length, holding_cap: cap }} />
      <Fold title="Eligibility classifications by timeframe">
        <TableExplorer key={width} id={audit + "eligibility-counts.csv"} title="Eligibility classifications" initial={{ minutes: width }} />
      </Fold>
    </Card>
  </>
}

function EligibilityCount({ minutes, length, title }: { minutes: string; length: string; title: string }) {
  const result = useLab<TableData>(tableKey(audit + "usable-opportunities.csv", { prior_sessions: length, minutes }, 1, 250))
  const value = result.data ? count(total(result.data.rows.filter(equity), "stock_and_spy_prior_and_current_complete")) : "—"
  return <Stat title={title} value={value} detail={human("complete eligible observations")} />
}
