import { ArrowRight, ArrowUpRight, BookOpen, CalendarDays, ChartCandlestick, ChartNoAxesCombined, Database, Filter, FlaskConical, History, Layers3 } from "lucide-react"
import { useState } from "react"
import { Empty, Fold, Loading, Notice } from "./shared"
import { Badge } from "./ui/badge"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { routeTo } from "@/lib/radar"
import { artifactPath, artifactUrl, useLab, type Artifact, type Catalog, type Integrity, type Phase } from "@/lib/research-lab"
import { Backtesting } from "./research-lab-backtesting"
import { Phase4Milestones, Phase4Readiness, Phase4Research } from "./phase4-research"
import { DataIntegrity, Gate, IntegrityStats, MultiTimeframe } from "./research-lab-integrity"
import { count, Heading, labTo, Markdown, Picker, preferredMetrics, SimpleTable, StatusBadge, TableExplorer } from "./research-lab-shared"

const tabs = [
  ["overview", "Research Overview", FlaskConical], ["selection", "Stock Selection", Filter], ["comparison", "Strategy Comparison", Layers3],
  ["annual", "Annual Results", CalendarDays], ["trade-review", "Trade Visual Review", ChartCandlestick],
  ["integrity", "Data Integrity", Database], ["experiments", "Strategy Experiments", Layers3], ["backtesting", "Backtesting Results", ChartNoAxesCombined],
  ["timeframes", "Multi-Timeframe Analysis", ChartNoAxesCombined], ["history", "Research History", History],
] as const

export default function ResearchLab({ section, focus, dark }: { section?: string; focus?: string; dark: boolean }) {
  const active = tabs.find(([id]) => id === section)?.[0] ?? "overview"
  const catalog = useLab<Catalog>("")
  const audit = useLab<Integrity>(["overview", "integrity", "timeframes"].includes(active) ? "/integrity" : null)
  const data = catalog.data
  const integrity = audit.data?.available ? audit.data : undefined
  const stageTests = data?.verification.find(row => row.scope === "3.4B.3A")?.passed
  const restrictedFiles = Boolean(data?.phases.some(phase => phase.files.some(file => file.id === "alpaca-intraday-integrity/usable-opportunities.csv")))
  return <section className="research research-lab">
    <div className="page-heading research-page-heading lab-title">
      <div><h1>Research Lab</h1><p>Historical experiments, backtests and data integrity</p></div>
      <Badge variant="outline"><BookOpen size={13} aria-hidden /> Read-only archive</Badge>
    </div>
    <nav className="research-nav lab-nav" aria-label="Research Lab sections">{tabs.map(([id, name, Icon]) =>
      <a key={id} href={labTo(id)} aria-current={active === id ? "page" : undefined}><Icon size={16} aria-hidden />{name}</a>)}</nav>
    {catalog.pending && <Loading label="Loading historical research" />}
    {catalog.error && <Notice error>{catalog.error}</Notice>}
    {audit.error && <Notice error>{audit.error}</Notice>}
    {data && <>
      {active === "overview" && <Overview catalog={data} integrity={integrity} stageTests={stageTests} />}
      {active === "experiments" && <Experiments catalog={data} focus={focus} />}
      {active === "backtesting" && <Backtesting catalog={data} dark={dark} />}
      {active === "history" && <HistoryPanel catalog={data} focus={focus} />}
      {(active === "selection" || active === "comparison" || active === "annual" || active === "trade-review") &&
        <Phase4Research key={`${active}/${focus ?? ""}`} view={active} focus={focus} dark={dark} />}
      {active === "integrity" && <Phase4Readiness />}
      {(active === "integrity" || active === "timeframes") && audit.pending && <Loading label="Loading Stage 1 archive audit" />}
      {(active === "integrity" || active === "timeframes") && audit.data && !integrity && <Card className="research-panel"><Empty title="Stage 1 artifacts are unavailable">
        The local archive reports can be added separately. The documented milestones remain in <a className="text-link" href={labTo("history", "3.4B.3A")}>Research History</a>.
      </Empty></Card>}
      {active === "integrity" && integrity && <DataIntegrity data={integrity} tests={stageTests} dark={dark} restrictedFiles={restrictedFiles} />}
      {active === "timeframes" && integrity && <MultiTimeframe data={integrity} dark={dark} restrictedFiles={restrictedFiles} />}
    </>}
  </section>
}

function Overview({ catalog, integrity, stageTests }: { catalog: Catalog; integrity?: Integrity; stageTests?: number }) {
  const archiveCount = catalog.phases.reduce((sum, phase) => sum + phase.files.length, 0)
  const recent = catalog.phases.slice(-4).reverse()
  return <>
    <div className="lab-overview-hero">
      <div className="lab-hero-main">
        <div className="lab-overline"><FlaskConical size={16} aria-hidden /> Phase 4 · Foundation and data readiness</div>
        <h2>Dynamic stock selection</h2>
        <p>Research repeatable support bounces and low recoveries in liquid US-listed common stocks, with eligibility measured as of each historical session.</p>
        <div className="research-actions">
          <Button size="sm" asChild><a href={labTo("selection")}>Explore stock selection <ArrowRight size={15} /></a></Button>
          <Button size="sm" variant="outline" asChild><a href={labTo("history", "4.0")}>Read the protocol</a></Button>
        </div>
      </div>
      <aside className="lab-hero-status" aria-label="Archive status">
        <p>Current checkpoint</p>
        <strong>Phase 4.1 readiness</strong>
        <StatusBadge status="readiness" />
        <span className="research-note">2016 pilot awaiting approval · broad daily coverage incomplete</span>
        <div className="lab-hero-counts"><span><b>{count(catalog.phases.length)}</b> milestones</span><span><b>{count(archiveCount)}</b> local artifacts</span></div>
      </aside>
    </div>
    <div className="research-overview-columns">
      <Card className="research-panel">
        <Heading title="Trading rules under review" />
        <ul className="lab-list"><li>US-listed common stocks, including qualifying names outside the S&amp;P 500 and eligible former listings. Prior 20 completed sessions must average above 2 million as-traded shares.</li>
          <li>Compare range support bounce, 52-day low recovery and 52-week low recovery. Test direct and completed-candle-confirmed entry.</li>
          <li>Volatility stops and targets buffered inside resistance. Require at least 1.5R after costs and hold until a protective, target or documented terminal exit.</li></ul>
        <a className="text-link" href={labTo("comparison")}>Compare strategies and risk rules <ArrowRight size={14} className="lab-inline" /></a>
      </Card>
      <Card className="research-panel"><Heading title="Research calendar" />
        <SimpleTable title="Research calendar" headers={["Dates", "Use"]} rows={[
          ["2015", "Warm-up data · earlier tail needed where strict full history requires it"], ["2016–2020", "Exploratory training"],
          ["2021–2022", "Previously examined validation"], ["2023–2025", "Locked final holdout"],
        ]} />
      </Card>
    </div>
    <Phase4Milestones />
    {integrity && <><Gate data={integrity} /><IntegrityStats data={integrity} tests={stageTests} /></>}
    <div className="research-overview-columns">
      <Card className="research-panel">
        <Heading title="What the evidence supports" />
        <dl className="lab-evidence">
          <div><dt><StatusBadge status="engineering" /></dt><dd>The execution and integration tests check engineering behavior.</dd></div>
          <div><dt><StatusBadge status="exploratory" /></dt><dd>Training and regime results describe the observed samples.</dd></div>
          <div><dt><StatusBadge status="inconclusive" /></dt><dd>Independent support-recovery validation fell short of its prespecified sample requirements.</dd></div>
        </dl>
        <p className="research-note">No strategy has a validated trading edge in this archive. The 2023–2025 final holdout remains reserved.</p>
      </Card>
      <Card className="research-panel">
        <Heading title="Recent milestones" />
        <ul className="lab-recent">{recent.map(phase => <li key={phase.id}>
          <a href={labTo("history", phase.id)}><span>{phase.id}</span>{phase.title}<ArrowUpRight size={14} aria-hidden /></a>
        </li>)}</ul>
      </Card>
    </div>
    <Verification rows={catalog.verification} />
  </>
}

function Verification({ rows }: { rows: Catalog["verification"] }) {
  return <Card className="research-panel">
    <Heading title="Saved verification results" detail="Suite counts come from dated local receipts. Engineering results do not measure strategy performance." />
    {rows.length ? <SimpleTable title="Verification results" headers={["Suite", "Passed", "Failed", "Skipped", "Verified", "Evidence"]}
      rows={rows.map(row => [row.suite, count(row.passed), count(row.failed), count(row.skipped), row.verified_at.slice(0, 10), row.evidence])} />
      : <Empty title="No local verification receipts">The sources and methodology are still available in Research History.</Empty>}
  </Card>
}

function Experiments({ catalog, focus }: { catalog: Catalog; focus?: string }) {
  const experiments = catalog.phases.filter(phase => /^(3\.3|3\.4A|3\.5)/.test(phase.id))
  const phase = experiments.find(item => item.id === focus) ?? experiments.find(item => item.id === "3.4A.2") ?? experiments[0]
  return <>
    <div className="lab-section-heading"><Heading title="Strategy experiments" detail="Compare the saved studies, including arms that failed, were rejected or could not be scored." />
      <Button asChild size="sm" variant="outline"><a href={routeTo("backtesting", "strategies")}>Original strategy comparisons <ArrowUpRight size={14} /></a></Button></div>
    <div className="lab-experiments">
      {experiments.map(item => <a href={labTo("experiments", item.id)} aria-current={item.id === phase?.id ? "true" : undefined} className="lab-experiment" key={item.id}>
        <span className="lab-experiment-id">Phase {item.id}</span><strong>{item.title}</strong><StatusBadge status={item.status} />
      </a>)}
    </div>
    {phase && <PhaseEvidence key={phase.id} phase={phase} showConfigurations />}
  </>
}

function HistoryPanel({ catalog, focus }: { catalog: Catalog; focus?: string }) {
  const active = catalog.phases.find(item => item.id === focus) ?? catalog.phases.at(-1)
  const days = [...new Set(catalog.phases.map(phase => phase.date))]
  return <>
    <Heading title="Research history" detail="Follow each project decision and open the source reports, methods and local records." />
    <div className="lab-history">
      <Card className="research-panel lab-timeline">
        {days.map(day => <div className="lab-timeline-day" key={day}>
          <time dateTime={day}>{day}</time>
          <ol>{catalog.phases.filter(item => item.date === day).map(item => <li key={item.id}><a href={labTo("history", item.id)} aria-current={item.id === active?.id ? "true" : undefined}>
            <span>{item.id}</span><strong>{item.title}</strong></a></li>)}</ol>
        </div>)}
      </Card>
      <div className="lab-stack">{active && <PhaseEvidence key={active.id} phase={active} />}
        <Card className="research-panel">
          <Heading title="Open decisions" />
          <ul className="lab-list">
            <li>Approve a historical daily data source and the Phase 4 protocol before authorizing the 2016 pilot.</li>
            <li>Resolve the remaining SIP gaps and cash-action discrepancies before broad intraday replay or expansion.</li>
            <li>Document complete-input criteria and outcome bounds before any restricted price-only study.</li>
            <li>Keep the 2023–2025 holdout reserved.</li>
          </ul>
        </Card>
      </div>
    </div>
    <Verification rows={catalog.verification} />
  </>
}

function PhaseEvidence({ phase, showConfigurations = false }: { phase: Phase; showConfigurations?: boolean }) {
  const [view, setView] = useState("protocol")
  const notes = useLab<{ markdown: string; protocols: { title: string; markdown: string }[] }>(`/phase/${phase.id}`)
  const reports = phase.files.filter(item => item.type === "md")
  const tables = phase.files.filter(item => item.type === "csv")
  const views: [string, string][] = [["protocol", "Documented findings"], ...reports.map(item => [item.id, item.label] as [string, string])]
  const markdown = useLab<{ markdown: string }>(view === "protocol" ? null : `/report/${artifactPath(view)}`)
  const selected = view === "protocol" ? notes : markdown
  const [dataset, setDataset] = useState(showConfigurations ? phase.configurations ?? "" : "")
  const table = tables.find(item => item.id === dataset)
  return <div className="lab-stack">
    <Card className="research-panel">
      <div className="lab-split"><Heading title={phase.title} detail={`Phase ${phase.id} · ${phase.date}`} /><StatusBadge status={phase.status} /></div>
      {phase.summary_only && <Notice><strong>Summary-only evidence.</strong> Tracked aggregate results are available. Complete source artifacts and input verification are unavailable in this bundle.</Notice>}
      <dl className="lab-phase-summary"><div><dt>Research question</dt><dd>{phase.question}</dd></div><div><dt>Recorded conclusion</dt><dd>{phase.conclusion}</dd></div></dl>
      {reports.length > 0 && <Picker label="Research report" options={views} value={view} change={setView} />}
      {selected.pending && <Loading label="Loading the saved report" />}
      {selected.error && <Notice error>{selected.error}</Notice>}
      {selected.data?.markdown && <Markdown source={selected.data.markdown} />}
      {notes.data?.protocols.map(protocol => <Fold key={protocol.title} title={protocol.title}><Markdown source={protocol.markdown} /></Fold>)}
    </Card>
    {tables.length > 0 && <Card className="research-panel">
      <Heading title="Saved comparisons and data tables" detail="Filters preserve the original records and their sample definitions." />
      <Picker label="Research table" options={[["", "Select a table"], ...tables.map(item => [item.id, item.label] as [string, string])]} value={dataset} change={setDataset} />
      {table && <TableExplorer key={table.id} id={table.id} title={table.label} preferred={table.id === phase.configurations ? preferredMetrics : undefined} />}
    </Card>}
    {phase.files.length > 0 && <Card className="research-panel">
      <Heading title="Source artifacts" />
      <ul className="lab-artifacts">{phase.files.map(file => <ArtifactLink key={file.id} file={file} />)}</ul>
    </Card>}
  </div>
}

function ArtifactLink({ file }: { file: Artifact }) {
  const visual = file.type === "html"
  return <li><a href={artifactUrl(file.id)} className="text-link" target={visual ? "_blank" : undefined} rel={visual ? "noreferrer" : undefined}>
    {file.label} <ArrowUpRight size={12} className="lab-inline" aria-hidden />
  </a><span>{file.type.toUpperCase()} · {file.bytes < 1048576 ? Math.max(1, Math.round(file.bytes / 1024)) + " KB" : (file.bytes / 1048576).toFixed(1) + " MB"}</span></li>
}
