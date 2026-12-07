import { ArrowRight, BookOpen, ChartNoAxesCombined, Database, FlaskConical, LayoutDashboard } from "lucide-react"
import { useState, type ReactNode } from "react"
import { routeTo } from "@/lib/radar"
import { artifactUrl, statusLabels, tableKey, useLab, type Experiment, type Integrity, type Phase, type TableData, type Workspace } from "@/lib/research-lab"
import { labLink, strategyLabels, strategyPlans, workspaceTo, type StrategyKey } from "@/lib/research-workspace"
import { AnnualView, Phase4Readiness, Phase4Research, PlannedComparison, Receipt } from "./phase4-research"
import { useResearch } from "./research-dashboard"
import type { Summary } from "@/lib/research"
import HistoricalResearch from "./research-dashboard"
import { PhaseEvidence } from "./research-evidence"
import { DataIntegrity, Gate, MultiTimeframe } from "./research-lab-integrity"
import { count, Heading, human, Markdown, Picker, SimpleTable, TableExplorer } from "./research-lab-shared"
import { ResearchResults } from "./research-results"
import { Empty, Fold, Loading, Notice } from "./shared"
import { Button } from "./ui/button"
import { Card } from "./ui/card"

const tabs = [
  ["overview", "Overview", LayoutDashboard], ["data", "Data", Database], ["experiments", "Experiments", FlaskConical],
  ["results", "Results", ChartNoAxesCombined], ["journal", "Journal", BookOpen],
] as const

const roadmap = [
  ["Foundation and publication", "Completed", workspaceTo("journal", "timeline", "4.0")],
  ["Daily historical data verification", "In progress", workspaceTo("data")],
  ["Broad US 2016 pilot", "Blocked", workspaceTo("data", "selection")],
  ["2017–2020 training and 2021–2022 validation", "Pending", workspaceTo("experiments")],
  ["2023–2025 final holdout", "Locked", workspaceTo("results")],
] as const

const dataLinks = [
  ["", "Data readiness"], ["selection", "Stock eligibility"], ["integrity", "Intraday integrity"], ["timeframes", "Multi-timeframe eligibility"],
] as const
const experimentLinks = [["", "Current Research"], ["archive", "Research Archive"]] as const
const journalLinks = [["", "Research timeline"], ["reports", "Saved reports"]] as const
type Links = readonly (readonly [string, string])[]
type Note = { markdown: string; protocols: { title: string; markdown: string }[] }

type Entry = {
  id: string; title: string; question: string; strategy: string; period: string; status: string; conclusion: string
  phase?: Phase; experiment?: Experiment; plan?: StrategyKey
}

function getEntries(workspace: Workspace): Entry[] {
  const planned = Object.entries(strategyPlans).map(([key, plan]) => ({
    id: key, title: plan.title, question: plan.question, strategy: key, plan: key as StrategyKey,
    period: "2016 pilot planned. Later partitions pending.", status: "Blocked · planned protocol", conclusion: plan.conclusion,
  }))
  const published = workspace.experiments.map(experiment => ({
    id: "published:" + experiment.experiment_id, title: experiment.title,
    question: experiment.question ?? strategyPlans[experiment.configuration.strategy].question,
    strategy: experiment.configuration.strategy, period: experiment.period.start + " to " + experiment.period.end,
    status: experiment.verification === "reconciled" ? "Reconciled" : human(experiment.verification),
    conclusion: experiment.conclusion ?? "Approved evidence is available. Consult the saved results and limitations.",
    experiment,
  }))
  const archived = workspace.phases.filter(phase => phase.strategy && phase.period).map(phase => ({
    ...phase, strategy: phase.strategy!, period: phase.period!, phase, status: statusLabels[phase.status],
  }))
  return [...published, ...planned, ...archived]
}

const evidence = (phase: Phase) => phase.summary_only ? "Summary-only" : ({
  engineering: "Verified", exploratory: "Exploratory", pilot: "Recorded", inconclusive: "Recorded",
  rejected: "Recorded", blocked: "Recorded", restricted: "Recorded", readiness: "Verified",
}[phase.status])

function Secondary({ tab, label, view = "", links }: { tab: string; label: string; view?: string; links: Links }) {
  return <nav className="workspace-secondary" aria-label={label}>{links.map(([id, title]) =>
    <a key={id} href={id ? workspaceTo(tab, id) : workspaceTo(tab)} aria-current={view === id ? "page" : undefined}>{title}</a>)}</nav>
}

function Back({ tab, view, children }: { tab: string; view?: string; children: ReactNode }) {
  return <nav className="workspace-breadcrumb" aria-label="Breadcrumb"><a href={workspaceTo()}>Research</a><span aria-hidden="true">/</span>
    <a href={view ? workspaceTo(tab, view) : workspaceTo(tab)}>{children}</a></nav>
}

export default function ResearchWorkspace({ tab, view, focus, dark }: { tab: string; view?: string; focus?: string; dark: boolean }) {
  const active = tabs.find(([id]) => id === tab)?.[0] ?? "overview"
  const query = useLab<Workspace>("/workspace")
  const workspace = query.data
  return <section className="research research-lab workspace">
    <div className="page-heading research-page-heading"><div><h1>Research</h1><p>Historical studies and data readiness</p></div></div>
    <nav className="research-nav workspace-nav" aria-label="Research sections">{tabs.map(([id, label, Icon]) =>
      <a key={id} href={workspaceTo(id)} aria-current={active === id ? "page" : undefined}><Icon size={16} aria-hidden />{label}</a>)}</nav>
    {query.pending && <Loading label="Loading research catalog" />}
    {query.error && <Notice error>{query.error}</Notice>}
    {workspace && <>
      {active === "overview" && <Overview workspace={workspace} />}
      {active === "data" && <Data key={view} workspace={workspace} view={view} focus={focus} dark={dark} />}
      {active === "experiments" && <Experiments workspace={workspace} view={view} focus={focus} dark={dark} />}
      {active === "results" && <ResearchResults workspace={workspace} view={view} focus={focus} dark={dark} />}
      {active === "journal" && <Journal workspace={workspace} view={view} focus={focus} dark={dark} />}
    </>}
  </section>
}

function Overview({ workspace }: { workspace: Workspace }) {
  const summary = useResearch<Summary>("")
  const readiness = workspace.phases.find(phase => phase.id === "4.1")
  const usable = summary.value?.coverage
  return <>
    <div className="lab-overview-hero">
      <div className="lab-hero-main"><div className="lab-overline">Current objective</div>
        <h2>Find repeatable support bounces and low recoveries</h2>
        <p>Study liquid US-listed common stocks using the listings, volume and prices that would have been available on each historical session.</p>
        <Button asChild size="sm"><a href={workspaceTo("data")}>Check data readiness <ArrowRight size={15} /></a></Button>
      </div>
      <aside className="lab-hero-status">
        <p>Current activity</p><strong>Historical daily data verification</strong>
        <p>{readiness?.conclusion}</p>
        <span className="workspace-state" data-state="Blocked">2016 broad US pilot blocked</span>
      </aside>
    </div>
    <div className="research-overview-columns">
      <Card className="research-panel"><Heading title="What is blocking the pilot?" />
        <p>Historical issuer identity, consistent as-traded volume, the full historical stock universe and permitted data usage need verification.</p>
        <p className="research-note">Next step in the recorded plan is to qualify a bounded 2015–2016 sample against those gates.</p>
        <a className="text-link" href={labLink("history", "4.1")}>Read the readiness decision <ArrowRight size={14} className="lab-inline" /></a>
      </Card>
      <Card className="research-panel"><Heading title="What have we learned?" />
        <p>A reliable statistical trading edge has not been established. The independent support-recovery validation fell below its prespecified sample minimums.</p>
        <a className="text-link" href={workspaceTo("experiments", "archive", "3.4A.3")}>Read the independent validation <ArrowRight size={14} className="lab-inline" /></a>
      </Card>
    </div>
    {(usable || workspace.experiments.length > 0) && <dl className="workspace-metrics">
      {usable && <div><dt>Usable Yahoo training histories</dt><dd>{count(usable.usable)} / {count(usable.frozen)} <small>Frozen sample</small></dd></div>}
      <div><dt>Approved Phase 4 result receipts</dt><dd>{count(workspace.experiments.length)}</dd></div>
    </dl>}
    <Heading title="Strategies under review" />
    <div className="workspace-cards">{Object.entries(strategyPlans).map(([key, plan]) => {
      const latest = workspace.experiments.filter(item => item.configuration.strategy === key)
        .sort((a, b) => b.period.end.localeCompare(a.period.end))[0]
      return <a className="workspace-card" key={key} href={workspaceTo("experiments", "current", key)}>
        <strong>{plan.title} <ArrowRight size={15} aria-hidden /></strong>
        <p>{plan.pattern}</p>
        <dl><div><dt>Entry</dt><dd>Direct or confirmed at the close</dd></div>
          <div><dt>Risk</dt><dd>ATR stop and buffered resistance. {plan.reward}</dd></div>
          <div><dt>Status</dt><dd>{latest ? "Approved evidence available" : "Planned · pilot blocked"}</dd></div></dl>
        <p>{latest?.conclusion ?? plan.conclusion}</p>
      </a>
    })}</div>
    <Card className="research-panel"><Heading title="Research roadmap" />
      <ol className="workspace-roadmap">{roadmap.map(([label, status, href]) => <li key={label}>
        <a className="text-link" href={href}>{label}</a><span className="workspace-state" data-state={status}>{status}</span>
      </li>)}</ol>
    </Card>
  </>
}

function Data({ workspace, view, focus, dark }: { workspace: Workspace; view?: string; focus?: string; dark: boolean }) {
  const section = view ?? ""
  const audit = useLab<Integrity>(section !== "selection" ? "/integrity" : null)
  const integrity = audit.data?.available ? audit.data : undefined
  const stageTests = workspace.verification.find(row => row.scope === "3.4B.3A")?.passed
  const restrictedFiles = workspace.phases.some(phase => phase.files.some(file => file.id === "alpaca-intraday-integrity/usable-opportunities.csv"))
  const coverage = workspace.phases.flatMap(phase => phase.files).find(file => file.id === "expanded-support-coverage.csv")
  const readiness = useLab<Note>(section === "" ? "/phase/4.1" : null)
  return <>
    <Secondary tab="data" label="Data views" view={section} links={dataLinks} />
    {section === "selection" && <Phase4Research view="selection" focus={focus} publication={workspace} dark={dark} />}
    {section === "" && <>
      <Phase4Readiness />
      <div className="research-overview-columns">
        <Card className="research-panel"><Heading title="What must be verified" />
          <ul className="lab-list"><li>Dated listings, share classes, ticker changes and terminal proceeds.</li>
            <li>As-traded volume for the 2M-share filter, split factors and raw OHLC.</li>
            <li>A full warm-up with expected sessions and missing data distinguished from non-tradable sessions.</li>
            <li>Written usage, local retention and derived-report rights.</li></ul>
        </Card>
        <Card className="research-panel"><Heading title="Free-provider evaluation" />
          <p>Kibot, Yahoo Finance, Alpaca, Market History and EODHD were the providers reviewed for the bounded daily-data check.</p>
          <p className="research-note">The 30-stock evaluation has no approved local receipt. Provider discrepancies and sample counts are unavailable here. The cataloged 2016 pilot remains blocked.</p>
        </Card>
      </div>
      {readiness.error && <Notice error>{readiness.error}</Notice>}
      {readiness.data?.protocols.map(protocol => <Card className="research-panel" key={protocol.title}>
        <Fold title="Provider comparison, costs and recorded data checks"><Markdown source={protocol.markdown} /></Fold>
      </Card>)}
      <Card className="research-panel"><Heading title="Daily coverage by stock" detail="Saved training coverage and exclusions for the frozen expanded Yahoo sample." />
        {coverage ? <TableExplorer id={coverage.id} title="Daily coverage by stock"
          preferred={["symbol", "cohort", "coverage_status", "available_training", "expected_training", "missing_training_sessions", "archived_removal", "reason"]} />
          : <Empty title="Daily coverage details unavailable">The saved coverage CSV is required for stock-level inspection.</Empty>}
        <a className="text-link" href={workspaceTo("data", "selection")}>Open the stock eligibility funnel <ArrowRight size={14} className="lab-inline" /></a>
      </Card>
      {integrity && <Gate data={integrity} />}
    </>}
    {(section === "integrity" || section === "timeframes") && <>
      {audit.pending && <Loading label="Loading Stage 1 archive audit" />}
      {audit.error && <Notice error>{audit.error}</Notice>}
      {audit.data && !integrity && <Card className="research-panel"><Empty title="Stage 1 artifacts are unavailable">
        See the <a className="text-link" href={labLink("history", "3.4B.3A")}>documented restrictions and findings</a>.
      </Empty></Card>}
      {integrity && (section === "integrity" ? <DataIntegrity data={integrity} tests={stageTests} dark={dark} restrictedFiles={restrictedFiles} />
        : <><Gate data={integrity} /><MultiTimeframe data={integrity} dark={dark} restrictedFiles={restrictedFiles} /></>)}
    </>}
  </>
}

function Experiments({ workspace, view, focus, dark }: { workspace: Workspace; view?: string; focus?: string; dark: boolean }) {
  const entries = getEntries(workspace)
  const archive = view === "archive"
  const entry = entries.find(item => item.id === focus)
  if (view === "comparison") return <>
    <Back tab="experiments">Experiments</Back>
    <Phase4Research view="comparison" focus={focus} publication={workspace} dark={dark} />
  </>
  if (entry) return <ExperimentDetail entry={entry} />
  const visible = entries.filter(item => archive ? item.phase : !item.phase || item.id === "4.1")
  const groups = [...new Set(visible.map(item => item.strategy))]
  return <>
    <Secondary tab="experiments" label="Experiment catalog" view={archive ? "archive" : ""} links={experimentLinks} />
    <Heading title={archive ? "Archived experiments" : "Current experiments"} detail={archive ?
      "Saved studies and data investigations, including rejected and inconclusive work." : "Planned protocols and automatically published approved result receipts."} />
    {!archive && <a className="text-link" href={workspaceTo("experiments", "comparison")}>Compare strategy configurations <ArrowRight size={14} className="lab-inline" /></a>}
    {focus && <Notice>That experiment is unavailable in the current catalog.</Notice>}
    {groups.map(strategy => <section className="workspace-group" key={strategy}>
      <h3>{strategyLabels[strategy] ?? human(strategy)}</h3>
      <div className="workspace-cards">{visible.filter(item => item.strategy === strategy).map(item =>
        <a className="workspace-card" key={item.id} href={workspaceTo("experiments", archive ? "archive" : "current", item.id)}>
          <strong>{item.title} <ArrowRight size={15} aria-hidden /></strong><p>{item.question}</p>
          <div className="workspace-meta">{item.period} · {item.status}{item.phase ? " · Phase " + item.phase.id : ""}</div>
          <p>{item.conclusion}</p>
        </a>)}</div>
    </section>)}
  </>
}

function Story({ title, rows }: { title: string; rows: [string, ReactNode][] }) {
  return <Card className="research-panel"><Heading title={title} />
    <dl className="workspace-story">{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  </Card>
}

function ExperimentDetail({ entry }: { entry: Entry }) {
  const { phase, experiment, plan } = entry
  const method = plan ? strategyPlans[plan] : undefined
  const plannedProtocol = useLab<Note>(method ? "/phase/4.0" : null)
  const report = phase?.files.find(file => file.type === "md")
  const visual = phase?.files.find(file => file.type === "html")
  const resultYear = experiment?.annual[0]?.year ?? experiment?.period.start.slice(0, 4) ?? "2016"
  const journalLink = phase ? labLink("history", phase.id) : workspaceTo("journal", "timeline", "4.0")
  const resultsLink = phase?.annual_source ? workspaceTo("results", "annual", phase.id)
    : experiment ? workspaceTo("results", "annual", entry.id + ":" + resultYear) : journalLink
  const source = <a className="text-link" href={report ? artifactUrl(report.id) : journalLink}>{report ? "Saved source report" : "Recorded methodology"}</a>
  return <>
    <Back tab="experiments" view={phase ? "archive" : undefined}>{phase ? "Research Archive" : "Current Research"}</Back>
    <Heading title={entry.title} detail={[entry.period, entry.status, phase ? "Phase " + phase.id : experiment?.strategy_version].filter(Boolean).join(" · ")} />
    <div className="research-actions">
      <a className="text-link" href={workspaceTo("data")}>Data readiness</a>
      <a className="text-link" href={resultsLink}>{phase?.annual_source || experiment ? "Annual results" : "Journal decision"}</a>
      {experiment && <a className="text-link" href={workspaceTo("results", "phase4-trades", entry.id + ":" + resultYear)}>Trade evidence</a>}
    </div>
    <Story title="Experiment record" rows={[
      ["Objective", entry.question],
      ["Hypothesis", experiment?.hypothesis ?? (method ? method.pattern : "See the documented research question and comparison in the source evidence.")],
      ["Rules", experiment?.configuration.details ?? phase?.method ?? (method ? "Compare direct and completed-candle-confirmed entries. Apply ATR stops and buffer targets inside resistance." : source)],
      ["Data", experiment ? <>{experiment.manifest.source} · {experiment.manifest.coverage}</> : method ? "Point-in-time US common stocks, including eligible former listings. Prior 20-session average volume must exceed 2 million as-traded shares." : phase?.dataset ?? entry.period],
      ["Configurations", experiment ? `${human(experiment.configuration.entry)} entry · ${experiment.strategy_version}` :
        method ? `0.5×, 1.0× or 1.5× ATR stops and range-width or ATR buffers. ${method.reward}` :
          phase?.configurations ? "The saved configuration table is available below." : source],
      ["Results", experiment || phase?.annual_source ? <a className="text-link" href={resultsLink}>Open the published annual evidence</a> :
        method ? "Scored outcomes are unavailable for this planned protocol." : entry.conclusion],
      ["Visual examples", visual ? <a className="text-link" href={artifactUrl(visual.id)} target="_blank" rel="noreferrer">Saved annotated examples</a> :
        experiment ? <a className="text-link" href={workspaceTo("results", "phase4-trades", entry.id + ":" + resultYear)}>Saved trades and candlestick evidence</a> :
          method ? "Visual evidence is pending a scored run." : "This catalog entry has no attached chart. See saved sources for supporting cases."],
      ["Limitations", experiment?.limitations.join(" ") ?? (method ? "Historical identity, as-traded volume, completeness and rights gates are open." : phase?.summary_only ?
        "Summary-only evidence. Full source inputs and ledgers are unavailable." : source)],
      ["Conclusion", entry.conclusion],
      ["Next step", experiment?.next_step ?? (method ? "Resolve the data gates and obtain protocol and pilot approval." : <a className="text-link" href={journalLink}>Review the recorded decision and subsequent work</a>)],
    ]} />
    {phase && <PhaseEvidence key={phase.id} phase={phase} showConfigurations compact />}
    {experiment && <><AnnualView year={String(resultYear)} experiment={experiment} /><Receipt experiment={experiment} /></>}
    {method && <><PlannedComparison />{plannedProtocol.data?.protocols.map(protocol =>
      <Card className="research-panel" key={protocol.title}><Fold title={protocol.title}><Markdown source={protocol.markdown} /></Fold></Card>)}</>}
  </>
}

function Journal({ workspace, view, focus, dark }: { workspace: Workspace; view?: string; focus?: string; dark: boolean }) {
  const published = focus?.startsWith("published:") ? getEntries(workspace).find(item => item.id === focus)?.experiment : undefined
  const phase = workspace.phases.find(item => item.id === focus)
  const next = phase ? workspace.phases[workspace.phases.indexOf(phase) + 1] : undefined
  const report = phase?.files.find(file => file.type === "md")
  return <>
    <Secondary tab="journal" label="Journal views" view={view === "reports" ? "reports" : ""} links={journalLinks} />
    {view === "reports" ? <HistoricalResearch section="journal" focus={focus} dark={dark} /> : <>
      {(phase || published) && <Back tab="journal">Research timeline</Back>}
      {phase && <>
        <Heading title={phase.title} detail={`${phase.date} · Phase ${phase.id} · ${evidence(phase)}`} />
        <div className="research-actions">
          {phase.strategy && <a className="text-link" href={workspaceTo("experiments", "archive", phase.id)}>Experiment</a>}
          <a className="text-link" href={workspaceTo("data", phase.id.startsWith("3.4B") ? "integrity" : "")}>Dataset</a>
          <a className="text-link" href={phase.annual_source ? workspaceTo("results", "annual", phase.id) : workspaceTo("results")}>Results</a>
          {report && <a className="text-link" href={artifactUrl(report.id)}>Source report</a>}
        </div>
        <Story title="Research decision" rows={[
          ["Question", phase.question], ["What was tested", phase.method ?? phase.period ?? phase.title],
          ["Finding and decision", phase.conclusion],
          ["What followed", next ? <a className="text-link" href={labLink("history", next.id)}>{next.title}</a> : "Resolve the historical daily data gates before seeking scored-pilot approval."],
        ]} />
        <PhaseEvidence key={phase.id} phase={phase} compact />
      </>}
      {published && <Story title={published.title} rows={[
        ["Question", published.question ?? strategyPlans[published.configuration.strategy].question],
        ["What was tested", published.configuration.details], ["Finding and decision", published.conclusion ?? "See the approved results and evidence limits."],
        ["What comes next", published.next_step ?? "No next step recorded in this receipt."],
        ["Evidence", <a className="text-link" href={workspaceTo("experiments", "current", focus!)}>Open experiment and data manifest</a>],
      ]} />}
      {!phase && !published && <>
        <Heading title="Research timeline" detail="Recorded questions, results and decisions in project order." />
        <ol className="workspace-journal">
          {[...workspace.phases].reverse().map(item => <li key={item.id}><a href={labLink("history", item.id)} className="workspace-card">
            <div className="workspace-meta">{item.date} · Phase {item.id} · {evidence(item)}</div>
            <strong>{item.title} <ArrowRight size={15} aria-hidden /></strong><p>{item.conclusion}</p>
          </a></li>)}
        </ol>
        <Card className="research-panel"><Heading title="Publication and pending work" />
          {workspace.experiments.map(item => <p key={item.experiment_id}><a className="text-link" href={workspaceTo("journal", "timeline", "published:" + item.experiment_id)}>{item.title}</a> · {human(item.verification)} · evidence through {item.period.end}</p>)}
          <p><a className="text-link" href={workspaceTo("experiments")}>2016 dynamic selection protocols</a> · Planned</p>
        </Card>
        <Card className="research-panel"><Heading title="Saved verification results" />
          {workspace.verification.length ? <SimpleTable title="Verification results" headers={["Suite", "Passed", "Failed", "Skipped", "Verified", "Evidence"]}
            rows={workspace.verification.map(row => [row.suite, count(row.passed), count(row.failed), count(row.skipped), row.verified_at.slice(0, 10), row.evidence])} />
            : <Empty title="No local verification receipts">Methodology remains available in <a className="text-link" href={routeTo("learn", "research")}>Learn</a>.</Empty>}
        </Card>
      </>}
    </>}
  </>
}
