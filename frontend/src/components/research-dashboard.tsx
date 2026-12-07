import { historicalLink as researchTo } from "@/lib/research-workspace"
import { ArrowRight, BookOpen, Search } from "lucide-react"
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { FigureChart } from "./chart"
import { ReportSummary, ReportTable, type TreeNode } from "./report-view"
import { Empty, Fold, Help, Loading, Notice } from "./shared"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { Input } from "./ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table"
import { errorMessage, fixed, int, money, request, routeTo, usePreference } from "@/lib/radar"
import {
  caps, costs, executionPolicies, formations, label, outcomes, strategies, studies, studyCurrency,
  type Concentration, type Configuration, type Coverage, type Distinct, type FigureResult,
  type Paired, type Sample, type StudyTrade, type Summary, type TradePage, type Verification,
} from "@/lib/research"

const count = (value: number | null | undefined) => value == null ? "—" : int.format(value)
const pct = (value: number | null | undefined) => value == null ? "—" : fixed(value * 100, 1) + "%"
const ratio = (value: number | null | undefined) => value == null ? "—" : fixed(value, 2)
const realized = (value: number | null | undefined) => value == null ? "—" : ratio(value) + "R"
const usd = (value: number | null | undefined, study?: string) => money(value ?? null, studyCurrency(study))
// The expanded study ran support bounce only. India adds the Phase 3.5B filter variants.
const studyStrategies = (study: string): Record<string, string> => study === "original" ? strategies : study === "india"
  ? Object.fromEntries(Object.entries(strategies).filter(([key]) => key === "support_bounce" || key.endsWith("filter")))
  : { support_bounce: strategies.support_bounce }
const sign = (value: number | null | undefined) => value == null || value === 0 ? "" : value > 0 ? "positive" : "negative"
const reasonLabel = (value: string | null) => label({}, value)
const kb = (section: string) => routeTo("learn", "research", section)
const documented = "research-dashboard"
const core = (row: Configuration) => row.formation === 60 && row.cap === 5 && row.cost === "baseline"
const configKey = (row: Configuration) => [row.study, row.strategy, row.formation, row.cap, row.execution, row.cost].join(":")

export function useResearch<T>(key: string | null) {
  const [state, setState] = useState<{ key: string; value?: T; error?: string }>()
  useEffect(() => {
    if (key === null) return
    const controller = new AbortController()
    request<T>("research" + key, { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setState({ key, value })
    }).catch(error => { if (!controller.signal.aborted) setState({ key, error: errorMessage(error) }) })
    return () => controller.abort()
  }, [key])
  const result = state?.key === key ? state : undefined
  return { value: result?.value, error: result?.error, pending: key !== null && !result }
}

function useTable<T>(summary: Summary, key: string) {
  const data = useResearch<{ rows: T[] }>(summary.tables.includes(key) ? "/table/" + key : null)
  return { ...data, rows: data.value?.rows ?? [] }
}

function Heading({ children, subtitle }: { children: ReactNode; subtitle?: string }) {
  return <div className="research-heading"><h2>{children}</h2>{subtitle && <p>{subtitle}</p>}</div>
}

function Grid({ headers, children, name }: { headers: string[]; children: ReactNode; name: string }) {
  return <div className="research-scroll" tabIndex={0} role="region" aria-label={name}>
    <Table aria-label={name}><TableHeader><TableRow>{headers.map(header => <TableHead key={header}>{header}</TableHead>)}</TableRow></TableHeader>
      <TableBody>{children}</TableBody></Table>
  </div>
}

function Item({ children, className }: { children?: ReactNode; className?: string }) {
  return <TableCell className={className}>{children ?? "—"}</TableCell>
}

function Stat({ name, value, detail }: { name: string; value: ReactNode; detail?: string }) {
  return <Card className="research-stat"><span>{name}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</Card>
}

function Select({ title, options, value, change, all }: {
  title: string; options: Record<string, string>; value: string; change: (value: string) => void; all?: string
}) {
  const id = useId()
  return <div className="research-field"><label htmlFor={id}>{title}</label><select id={id} value={value} onChange={event => change(event.target.value)}>
    {all && <option value="">{all}</option>}
    {Object.entries(options).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
  </select></div>
}

function NumberSelect({ title, values, value, change, all }: {
  title: string; values: number[]; value: string; change: (value: string) => void; all?: string
}) {
  return <Select title={title} options={Object.fromEntries(values.map(v => [String(v), v + " sessions"]))} value={value} change={change} all={all} />
}

function Modeled({ row }: { row: Configuration }) {
  return <>
    <Item>{count(row.signals)}</Item><Item>{count(row.fills)}</Item><Item>{count(row.skips)}</Item>
    <Item>{pct(row.win_rate)}</Item><Item className={sign(row.net_expectancy)}>{usd(row.net_expectancy, row.study)}</Item>
    <Item>{realized(row.average_realized_r)}</Item><Item>{ratio(row.profit_factor)}</Item>
  </>
}
const metrics = ["Signals", "Fills", "Skips", "Win rate", "Net per trade", "Mean R", "Profit factor"]

type TradeSearchSeed = { year: string; study: string; strategy: string; execution: string; stock: string; outcome: string }
type SaveTradeFilters = (stock: string, outcome: string) => void

export default function HistoricalResearch({ section, focus, seed, saveTradeFilters, dark }: {
  section: string; focus?: string; seed?: TradeSearchSeed; saveTradeFilters?: SaveTradeFilters; dark: boolean
}) {
  const status = useResearch<Summary>("")
  const summary = status.value
  return <>
    {status.error && <Notice error>{status.error}</Notice>}
    {status.pending && <Loading label="Loading research bundle" />}
    {summary && !summary.available && section !== "journal" && <Card className="research-panel">
      <Empty title="Local research artifacts unavailable">{summary.message} <a className="text-link" href={kb(documented)}>Reproduction instructions</a></Empty>
    </Card>}
    {summary && section === "journal" && <Journal summary={summary} focus={focus} dark={dark} />}
    {summary?.available && <>
      {section === "reference" && <Overview summary={summary} />}
      {section === "comparison" && <Comparison summary={summary} />}
      {section === "configurations" && <Explorer summary={summary} />}
      {section === "trades" && <Trades summary={summary} seed={seed} saveTradeFilters={saveTradeFilters} dark={dark} />}
      {section === "visual" && <Visual focus={focus} dark={dark} />}
      {section === "risk" && <Risk summary={summary} />}
    </>}
  </>
}

function Overview({ summary }: { summary: Summary }) {
  const config = useTable<Configuration>(summary, "configurations")
  const known = config.rows.filter(row => core(row) && row.study === "expanded" && ["opening", "limit"].includes(row.execution))
  return <>
    <Heading subtitle="Studies from January 2016 through December 2020.">Research overview</Heading>
    <div className="research-stats">
      <Stat name="Frozen equities" value={count(summary.coverage?.frozen)} detail="Expanded historical cohort" />
      <Stat name="Usable histories" value={count(summary.coverage?.usable)} detail="Includes bounded pre-merger tapes" />
      <Stat name="Saved configurations" value={config.pending ? "…" : count(config.rows.length)} detail="Includes cost and fill sensitivities" />
      <Stat name="Reviewed charts" value={count(summary.sample_count)} detail="Fixed random sample" />
    </div>
    <Notice><strong>A reliable statistical trading edge has not been established.</strong> The saved studies use training results. Daily bars leave intraday limit fills uncertain, and unavailable securities leave survivorship bias.</Notice>
    <div className="research-overview-columns">
      <Card className="research-panel">
        <Heading subtitle="Expanded support bounce · 60-session formation · five-session cap">Reference performance</Heading>
        {config.error && <Notice error>{config.error}</Notice>}
        <Grid name="Reference performance" headers={["Execution", "Fills", "Net $/trade", "Mean R"]}>
          {known.map(row => <TableRow key={configKey(row)}><Item>{label(executionPolicies, row.execution)}</Item>
            <Item>{count(row.fills)}</Item><Item className={sign(row.net_expectancy)}>{usd(row.net_expectancy)}</Item><Item>{realized(row.average_realized_r)}</Item></TableRow>)}
        </Grid>
        {!known.length && !config.pending && <p className="muted">The expanded reference results are unavailable in this bundle.</p>}
        <Button size="sm" variant="outline" asChild><a href={researchTo("configurations")}>Explore configurations <ArrowRight size={14} /></a></Button>
      </Card>
      <Card className="research-panel">
        <Heading>Completed milestones</Heading>
        <ul className="research-milestones">{summary.milestones?.map(item => <li key={item.id}>
          <span>{item.id}</span><a href={routeTo("learn", item.document ?? "research", item.section)}>{item.title}</a>
          {item.report && <a className="text-link" href={researchTo("journal", item.id)}>Report</a>}
        </li>)}</ul>
      </Card>
    </div>
  </>
}

function Comparison({ summary }: { summary: Summary }) {
  const { rows, pending, error } = useTable<Configuration>(summary, "configurations")
  const totals = useTable<Distinct>(summary, "distinct")
  const [study, setStudy] = useState("original")
  const items = rows.filter(row => core(row) && row.study === study && ["opening", "limit"].includes(row.execution))
  return <>
    <Heading subtitle="Performance at 60 sessions and a five-session cap. Distinct and repeated entries count across the stored formation and cap grid.">Strategy comparison</Heading>
    <div className="research-filters"><Select title="Study universe" options={studies} value={study} change={setStudy} /></div>
    {(error || totals.error) && <Notice error>{error || totals.error}</Notice>}
    {(pending || totals.pending) && <Loading label="Loading strategy comparisons" />}
    {items.length ? <Grid headers={["Strategy", "Execution", "Distinct entries", "Repeated fills", ...metrics]} name="Strategies and execution">
      {items.map(row => {
        const entry = totals.rows.find(item => item.study === study && item.strategy === row.strategy && item.execution === row.execution && item.cost === "baseline")
        return <TableRow key={configKey(row)}><Item>{label(strategies, row.strategy)}</Item><Item>{label(executionPolicies, row.execution)}</Item>
          <Item>{count(entry?.distinct)}</Item><Item>{count(entry?.repeated)}</Item><Modeled row={row} /></TableRow>
      })}
    </Grid> : !pending && <Empty title="No reference results">Publish the relevant saved study outputs.</Empty>}
    {study === "expanded" && <p className="research-note">The expanded study evaluated support bounce.</p>}
    {study === "india" && <p className="research-note">The India study evaluated support bounce and the Phase 3.5B filter variants.</p>}
  </>
}

function Explorer({ summary }: { summary: Summary }) {
  const { rows, pending, error } = useTable<Configuration>(summary, "configurations")
  const [study, setStudy] = useState("expanded")
  const [strategy, setStrategy] = useState("support_bounce")
  const [lookback, setLookback] = useState("60")
  const [cap, setCap] = useState("5")
  const [execution, setExecution] = useState("")
  const [cost, setCost] = useState("baseline")
  const results = rows.filter(row => row.study === study && (!strategy || strategy === row.strategy) && (!lookback || +lookback === row.formation)
    && (!cap || +cap === row.cap) && (!execution || execution === row.execution) && (!cost || cost === row.cost))
  return <>
    <Heading subtitle="Metrics come from local study outputs. An em dash indicates a metric the saved study could not define.">Configuration explorer</Heading>
    <div className="research-filters">
      <Select title="Study universe" options={studies} value={study} change={value => {setStudy(value); setStrategy(value === "original" ? "" : "support_bounce")}} />
      <Select title="Strategy" options={studyStrategies(study)} value={strategy} change={setStrategy} all="All strategies" />
      <NumberSelect title="Formation" values={formations} value={lookback} change={setLookback} all="All formations" />
      <NumberSelect title="Holding cap" values={caps} value={cap} change={setCap} all="All caps" />
      <Select title="Execution policy" options={executionPolicies} value={execution} change={setExecution} all="All execution policies" />
      <Select title="Transaction costs" options={costs} value={cost} change={setCost} all="All cost scenarios" />
    </div>
    {error && <Notice error>{error}</Notice>}
    {pending && <Loading label="Loading saved configurations" />}
    {results.length ? <>
      <p className="research-note" role="status">{count(results.length)} saved configurations <Help topic="methodology/research-dashboard-metrics" /></p>
      <Grid name="Saved configurations" headers={["Strategy", "Formation / cap", "Execution", "Costs", ...metrics, "Scored", "Unresolved", "Avg. win", "Avg. loss", "Avg. sessions", "Modeled costs", "95% net interval"]}>
        {results.map(row => <TableRow key={configKey(row)}><Item>{label(strategies, row.strategy)}</Item><Item>{row.formation} / {row.cap}</Item>
          <Item>{label(executionPolicies, row.execution)}</Item><Item>{label(costs, row.cost)}</Item><Modeled row={row} />
          <Item>{count(row.scored_trades)}</Item><Item>{count(row.unresolved_trades)}</Item><Item>{usd(row.average_winner, row.study)}</Item>
          <Item>{usd(row.average_loser, row.study)}</Item><Item>{ratio(row.average_holding_sessions)}</Item><Item>{usd(row.transaction_costs, row.study)}</Item>
          <Item>{row.expectancy_low == null ? "—" : usd(row.expectancy_low, row.study) + " to " + usd(row.expectancy_high, row.study)}</Item></TableRow>)}
      </Grid>
    </> : !pending && <Empty title="No saved configuration matches">Try another policy, cost scenario or study.</Empty>}
  </>
}

const initialSearch = { search: "", study: "expanded", strategy: "", symbol: "", outcome: "", reason: "", start: "", end: "",
  formation: "60", cap: "5", execution: "opening", cost: "baseline" }

function Trades({ summary, seed, saveTradeFilters, dark }: {
  summary: Summary; seed?: TradeSearchSeed; saveTradeFilters?: SaveTradeFilters; dark: boolean
}) {
  const [saved, setSaved] = usePreference("historical-trade-filters", initialSearch)
  const initial = seed ? {
    ...initialSearch, study: seed.study, strategy: seed.strategy, execution: seed.outcome === "rejected" ? "" : seed.execution,
    symbol: seed.stock, outcome: seed.outcome, start: seed.year + "-01-01", end: seed.year + "-12-31",
    ...(seed.outcome === "rejected" ? { cap: "", cost: "" } : {}),
  } : saved
  const [form, setForm] = useState(initial)
  const [query, setQuery] = useState(initial)
  const [sort, setSort] = useState({ sort: "signal", direction: "desc" })
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<StudyTrade | null>(null)
  const detail = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (selected) detail.current?.focus()
  }, [selected])
  const args = new URLSearchParams({ ...Object.fromEntries(Object.entries(query).filter(([, value]) => value)), page: String(page), ...sort })
  const result = useResearch<TradePage>("/trades?" + args.toString())
  const chart = useResearch<FigureResult>(selected ? "/trades/" + selected.id + "/chart" : null)
  const set = (key: keyof typeof form, value: string) => setForm(previous => ({ ...previous, [key]: value }))
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const filters = { ...form, symbol: form.symbol.trim().toUpperCase() }
    setSelected(null); setPage(1); setQuery(filters)
    if (seed) saveTradeFilters?.(filters.symbol, filters.outcome)
    else setSaved(filters)
  }
  function filterOutcome(value: string) {
    setForm(previous => {
      if (value === "rejected") return { ...previous, outcome: value, cap: "", execution: "", cost: "", study: seed?.study ?? "" }
      if (seed && previous.outcome === "rejected") return { ...previous, outcome: value, execution: seed.execution, cap: initialSearch.cap, cost: initialSearch.cost }
      return { ...previous, outcome: value }
    })
  }
  function changeSort(value: string) {
    const [field, direction] = value.split(":")
    setSort({ sort: field, direction })
    setPage(1)
  }
  return <>
    {seed ? <p className="research-note">Rows represent saved configuration occurrences in the selected signal year.</p> :
      <Heading subtitle="Rows represent a saved configuration occurrence. Date filters apply to signal dates.">Historical trade explorer</Heading>}
    <form className="research-trade-form" onSubmit={submit}>
      <div className="research-filters">
        <label className="research-field"><span>Search records</span><Input value={form.search} maxLength={100} placeholder="Symbol, date or reason" onChange={event => set("search", event.target.value)} /></label>
        <label className="research-field"><span>Symbol</span><Input value={form.symbol} placeholder="e.g. BMY" maxLength={16} onChange={event => set("symbol", event.target.value)} /></label>
        {!seed && <><Select title="Study universe" options={studies} value={form.study} change={value => set("study", value)} all="All studies" />
          <Select title="Strategy" options={strategies} value={form.strategy} change={value => set("strategy", value)} all="All strategies" /></>}
        <Select title="Outcome" options={outcomes} value={form.outcome} change={filterOutcome} all="All outcomes" />
        <Select title="Exit or rejection reason" options={Object.fromEntries((summary.reasons ?? []).map(reason => [reason, reasonLabel(reason)]))}
          value={form.reason} change={value => set("reason", value)} all="All reasons" />
        {!seed && <><label className="research-field"><span>Signal start date</span><Input type="date" value={form.start} onChange={event => set("start", event.target.value)} /></label>
          <label className="research-field"><span>Signal end date</span><Input type="date" value={form.end} onChange={event => set("end", event.target.value)} /></label></>}
      </div>
      <Fold title="Configuration filters"><div className="research-filters">
        <NumberSelect title="Formation" values={formations} value={form.formation} change={value => set("formation", value)} all="All formations" />
        <NumberSelect title="Holding cap" values={caps} value={form.cap} change={value => set("cap", value)} all="All caps" />
        {!seed && <Select title="Execution policy" options={executionPolicies} value={form.execution} change={value => set("execution", value)} all="All execution policies" />}
        <Select title="Transaction costs" options={costs} value={form.cost} change={value => set("cost", value)} all="All costs" />
      </div></Fold>
      <div className="research-actions"><Button type="submit" size="sm"><Search size={14} /> Search records</Button>
        <Button size="sm" type="button" variant="outline" onClick={() => {
          const reset = seed ? { ...initial, symbol: "", outcome: "", execution: seed.execution, cap: initialSearch.cap, cost: initialSearch.cost } : initialSearch
          setForm(reset); setQuery(reset); setPage(1); setSelected(null)
          if (seed) saveTradeFilters?.("", "")
          else setSaved(initialSearch)
        }}>Reset</Button></div>
    </form>
    <div className="research-filters"><Select title="Sort trades by" value={sort.sort + ":" + sort.direction} change={changeSort}
      options={{ "signal:desc": "Newest signal first", "signal:asc": "Oldest signal first", "symbol:asc": "Symbol A–Z",
        "outcome:asc": "Outcome", "realized_r:desc": "Highest realized R first", "realized_r:asc": "Lowest realized R first" }} /></div>
    {result.error && <Notice error>{result.error}</Notice>}
    {result.pending && <Loading label="Searching saved trade records" />}
    {query.outcome === "rejected" && <p className="research-note">Candidate-level rejections are available for the original studies. The expanded ledger saved eligible signals and execution decisions.</p>}
    {result.value && <p className="research-note" role="status">{count(result.value.total)} matching records</p>}
    {result.value?.rows.length ? <>
      <Grid name="Historical trade records" headers={["Symbol", "Signal", "Strategy", "Outcome", "Entry", "Target", "Stop", "Exit", "Realized R", "Net P/L", "Reason", "Chart"]}>
        {result.value.rows.map(row => <TableRow key={row.id} data-state={selected?.id === row.id ? "selected" : undefined}>
          <Item><b>{row.symbol}</b></Item><Item>{row.signal}</Item><Item>{label(strategies, row.strategy)}</Item>
          <Item className={row.outcome === "win" ? "positive" : row.outcome === "loss" ? "negative" : ""}>{label(outcomes, row.outcome)}</Item>
          <Item>{usd(row.entry, row.study)}</Item><Item>{usd(row.target, row.study)}</Item><Item>{usd(row.stop, row.study)}</Item><Item>{usd(row.exit, row.study)}</Item>
          <Item>{realized(row.realized_r)}</Item><Item className={sign(row.net_pnl)}>{usd(row.net_pnl, row.study)}</Item>
          <Item>{reasonLabel(row.reason)}</Item><Item><Button variant="ghost" size="sm" onClick={() => setSelected(row)} aria-label={"View chart for " + row.symbol + " " + row.signal}>View</Button></Item>
        </TableRow>)}
      </Grid>
      <div className="research-actions research-pagination">
        <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(value => value - 1)}>Previous</Button>
        <span>Page {page} of {Math.ceil(result.value.total / result.value.size)}</span>
        <Button size="sm" variant="outline" disabled={page * result.value.size >= result.value.total} onClick={() => setPage(value => value + 1)}>Next</Button>
      </div>
    </> : result.value && <Empty title="No matching records">Adjust the filters to broaden the search.</Empty>}
    {selected && <div ref={detail} tabIndex={-1}><Card className="research-panel research-trade-detail">
      <Heading>{selected.symbol} · {selected.signal}</Heading>
      <p className="research-note">{label(strategies, selected.strategy)} · {label(outcomes, selected.outcome)} · {label(executionPolicies, selected.execution)} · entry {selected.entry_date ?? "—"} · exit {selected.exit_date ?? "—"}</p>
      {selected.reason && <p className="research-note">{reasonLabel(selected.reason)}{selected.detail ? " · " + selected.detail : ""}</p>}
      <div className="research-chart-facts">
        <span>Entry <b>{usd(selected.entry, selected.study)}</b></span><span>Stop-loss <b>{usd(selected.stop, selected.study)}</b></span>
        <span>Target <b>{usd(selected.target, selected.study)}</b></span><span>Exit <b>{usd(selected.exit, selected.study)}</b></span>
        <span>Realized R <b>{realized(selected.realized_r)}</b></span>
      </div>
      <div className="research-chart-facts">
        <span>Entry band <b>{usd(selected.entry_low, selected.study)} to {usd(selected.entry_high, selected.study)}</b></span>
        <span>Scheduled session <b>{selected.scheduled ?? "—"}</b></span>
        <span>Invalidation <b>{usd(selected.invalidation, selected.study)}</b></span>
        <span>Range quality <b>{count(selected.quality)}</b></span>
      </div>
      {!!selected.ambiguities?.length && <p className="research-note">Daily-bar ambiguity · {selected.ambiguities.map(reasonLabel).join(", ")}</p>}
      {chart.error && <Notice>{chart.error}</Notice>}
      {chart.pending && <Loading label="Loading saved candles" />}
      {chart.value && <><p className="research-note">Dotted divider marks the signal close. Tinted candles show subsequent prices. Horizontal trade levels use saved values.</p>
        <FigureChart key={selected.id} figure={chart.value.figure} symbol={chart.value.symbol} asOf={chart.value.signal} dark={dark} historical /></>}
    </Card></div>}
  </>
}

function Visual({ focus, dark }: { focus?: string; dark: boolean }) {
  const list = useResearch<{ rows: Sample[] }>("/samples")
  const samples = list.value?.rows ?? []
  const caseNumber = samples.find(row => String(row.case) === focus)?.case ?? samples[0]?.case
  const reviewed = useResearch<Sample & { figure: FigureResult["figure"] }>(caseNumber ? "/samples/" + caseNumber : null)
  const sample = reviewed.value
  return <>
    <Heading subtitle="Ten winners and ten losers · 60-session formation · five-session cap · opening-only. Seed 340401.">Visual trade review</Heading>
    {(list.error || reviewed.error) && <Notice error>{list.error || reviewed.error}</Notice>}
    {(list.pending || reviewed.pending) && <Loading label="Loading the visual trade review" />}
    {samples.length ? <>
      <div className="research-filters"><Select title="Reviewed trade" options={Object.fromEntries(samples.map(row =>
        [row.case, row.symbol + " · " + row.signal + " · " + label(outcomes, row.outcome)]))} value={String(caseNumber)}
        change={value => {window.location.hash = researchTo("visual", value)}} /></div>
      {sample && <Card className="research-panel">
        <Heading subtitle={sample.signal + " · " + label(outcomes, sample.outcome) + " · " + usd(sample.net_pnl) + " per modeled share"}>{sample.symbol}</Heading>
        <div className="research-chart-facts">
          <span>Range quality <b>{count(sample.range_quality)}</b></span>
          <span>Support / resistance touches <b>{count(sample.support_touches)} / {count(sample.resistance_touches)}</b></span>
          <span>Realized R <b>{realized(sample.realized_r)}</b></span>
        </div>
        <p className="research-note">Left of the dotted line shows the formation known at the signal close. The tinted right side shows later prices through the modeled exit.</p>
        <FigureChart key={sample.case} figure={sample.figure} symbol={sample.symbol} asOf={sample.signal} dark={dark} historical />
      </Card>}
    </> : list.value && <Empty title="Reviewed charts unavailable">Generate and publish the diagnostic sample to display its saved charts.</Empty>}
  </>
}

function Risk({ summary }: { summary: Summary }) {
  const config = useTable<Configuration>(summary, "configurations")
  const interval = useTable<Paired>(summary, "uncertainty")
  const concentration = useTable<Concentration>(summary, "concentration")
  const cohorts = useTable<Configuration & { cohort: string }>(summary, "cohorts")
  const coverage = useTable<Coverage>(summary, "coverage")
  const [formation, setFormation] = useState("60")
  const [cap, setCap] = useState("5")
  const atCell = (row: { formation: number; cap: number }) => row.formation === +formation && row.cap === +cap
  const selected = config.rows.filter(row => row.study === "expanded" && atCell(row))
  const paired = interval.rows.find(atCell)
  const affected = coverage.rows.filter(row => row.coverage_status !== "complete" || row.request_end_exclusive !== "2021-01-01")
  const state = [config, interval, concentration, cohorts, coverage]
  return <>
    <Heading>Risk and reliability</Heading>
    <Notice><strong>A reliable statistical trading edge has not been established.</strong> Training-only estimates, uncertain limit fills, and incomplete historical membership and delisting coverage limit the research.</Notice>
    <div className="research-filters"><NumberSelect title="Formation" values={formations} value={formation} change={setFormation} />
      <NumberSelect title="Holding cap" values={caps} value={cap} change={setCap} /></div>
    {state.some(item => item.pending) && <Loading label="Loading risk and coverage" />}
    {state.find(item => item.error)?.error && <Notice error>{state.find(item => item.error)?.error}</Notice>}
    <Card className="research-panel">
      <Heading subtitle="Expanded support bounce. The intraday-exclusion scenario leaves only fills supportable at the open.">Execution and uncertainty</Heading>
      {paired && <p className="research-note">Paired limit minus opening expectancy {usd(paired.expectancy_difference)} · 95% date-block interval {usd(paired.expectancy_low)} to {usd(paired.expectancy_high)}</p>}
      {paired?.mean_r_difference != null && <p className="research-note">Paired mean R difference {realized(paired.mean_r_difference)} · 95% interval {realized(paired.mean_r_low)} to {realized(paired.mean_r_high)}</p>}
      {selected.length ? <Grid name="Cost and fill sensitivity" headers={["Execution", "Cost", "Fills", "Intraday fills", "Net $/trade", "Mean R", "Modeled costs", "95% $ interval"]}>
        {selected.map(row => <TableRow key={configKey(row)}><Item>{label(executionPolicies, row.execution)}</Item><Item>{label(costs, row.cost)}</Item>
          <Item>{count(row.fills)}</Item><Item>{count(row.intraday_fills)}</Item><Item className={sign(row.net_expectancy)}>{usd(row.net_expectancy)}</Item>
          <Item>{realized(row.average_realized_r)}</Item><Item>{usd(row.transaction_costs)}</Item>
          <Item>{row.expectancy_low == null ? "—" : usd(row.expectancy_low) + " to " + usd(row.expectancy_high)}</Item></TableRow>)}
      </Grid> : <p className="research-note">Saved cost results are unavailable.</p>}
    </Card>
    <div className="research-risk-columns">
      <Card className="research-panel"><Heading>Profit concentration</Heading>
        {concentration.rows.length ? <Grid name="Profit concentration" headers={["Policy", "Excluded", "Trades", "Net $/trade"]}>
          {concentration.rows.filter(atCell).map(row => <TableRow key={row.execution + row.exclude_top}>
            <Item>{label(executionPolicies, row.execution)}</Item><Item>{row.excluded || "None"}</Item><Item>{count(row.scored_trades)}</Item>
            <Item className={sign(row.net_expectancy)}>{usd(row.net_expectancy)}</Item></TableRow>)}
        </Grid> : <p className="research-note">Saved concentration results are unavailable.</p>}</Card>
      <Card className="research-panel"><Heading>Original versus expanded cohort</Heading>
        {cohorts.rows.length ? <Grid name="Cohort contribution" headers={["Cohort", "Policy", "Trades", "Net $/trade"]}>
          {cohorts.rows.filter(row => atCell(row) && row.cost === "baseline").map(row => <TableRow key={row.cohort + row.execution}>
            <Item>{row.cohort === "original" ? "Original ten" : "Remaining names"}</Item><Item>{label(executionPolicies, row.execution)}</Item>
            <Item>{count(row.scored_trades)}</Item><Item className={sign(row.net_expectancy)}>{usd(row.net_expectancy)}</Item></TableRow>)}
        </Grid> : <p className="research-note">Saved cohort results are unavailable.</p>}</Card>
    </div>
    <Card className="research-panel">
      <Heading subtitle={summary.coverage ? `${summary.coverage.usable} of ${summary.coverage.frozen} frozen equities had usable training histories.` : undefined}>Historical coverage</Heading>
      <Fold title="Unavailable and bounded histories">
        {affected.length ? <Grid name="Historical coverage exceptions" headers={["Symbol", "Sector", "Training bars", "Status", "Details"]}>
          {affected.map(row => <TableRow key={row.symbol}><Item>{row.symbol}</Item><Item>{row.sector}</Item>
            <Item>{count(row.available_training)} / {count(row.expected_training)}</Item>
            <Item>{row.coverage_status === "complete" ? "Bounded history" : row.coverage_status}</Item><Item>{row.reason || row.request_end_exclusive}</Item></TableRow>)}
        </Grid> : <p className="research-note">No coverage exceptions are available in this bundle.</p>}
      </Fold>
    </Card>
  </>
}

function Journal({ summary, focus, dark }: { summary: Summary; focus?: string; dark: boolean }) {
  const verification = useTable<Verification>(summary, "verification")
  const id = summary.reports.find(report => report.id === focus)?.id ?? summary.reports[0]?.id
  const report = useResearch<{ title: string; markdown: string }>(id ? "/reports/" + encodeURIComponent(id) : null)
  return <>
    <Heading subtitle="Methodology and reproduction are maintained in the Knowledge Base.">Research journal & verification</Heading>
    <div className="research-actions">
      <Button size="sm" variant="outline" asChild><a href={kb(documented)}><BookOpen size={15} /> Reproduce the studies</a></Button>
      <Button size="sm" variant="outline" asChild><a href={routeTo("learn", "methodology", "historical-execution-foundation")}>Execution methodology</a></Button>
    </div>
    <Card className="research-panel">
      <Heading subtitle="Regression and browser fixtures verify implementation. Historical study results come from saved market-data tapes.">Verification record</Heading>
      {verification.error && <Notice error>{verification.error}</Notice>}
      {verification.rows.length ? <Grid name="Test verification" headers={["Suite", "Passed", "Skipped", "Failed", "Verified", "Evidence"]}>
        {verification.rows.map(row => <TableRow key={row.suite}><Item>{row.suite}</Item><Item>{count(row.passed)}</Item><Item>{count(row.skipped)}</Item>
          <Item>{count(row.failed)}</Item><Item><time dateTime={row.verified_at}>{new Date(row.verified_at).toLocaleString()}</time></Item><Item>{row.evidence}</Item></TableRow>)}
      </Grid> : <p className="research-note">{verification.pending ? "Reading verification record…" : "No local verification run is recorded."}</p>}
    </Card>
    {id && <div className="research-filters"><Select title="Saved research report"
      options={Object.fromEntries(summary.reports.map(item => [item.id, item.id + " · " + item.title]))} value={id}
      change={value => {window.location.hash = researchTo("journal", value)}} /></div>}
    {report.error && <Notice error>{report.error}</Notice>}
    {report.pending && <Loading label="Loading saved report" />}
    {report.value && <ReportSummary key={"summary-" + id} markdown={report.value.markdown} />}
    {report.value && <article key={id} className="markdown research-journal">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
        table: ({ node }) => <ReportTable node={node as unknown as TreeNode} dark={dark} />,
        a: ({ href = "", children }) => {
          const sample = /^support-trade-review\.html(?:#case-(\d+))?$/.exec(href)
          if (sample) return <a href={researchTo("visual", sample[1] ?? "")}>{children}</a>
          if (/^https?:\/\//.test(href)) return <a href={href} target="_blank" rel="noreferrer">{children}</a>
          return <span>{children}</span>
        },
      }}>{report.value.markdown}</ReactMarkdown>
    </article>}
    {!id && <Empty title="Saved reports unavailable">The Knowledge Base remains available for methodology and reproduction instructions.</Empty>}
  </>
}
