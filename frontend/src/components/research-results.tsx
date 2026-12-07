import { ArrowRight } from "lucide-react"
import { usePreference } from "@/lib/radar"
import { annualMetrics, artifactUrl, useLab, type AnnualMetrics, type Workspace } from "@/lib/research-lab"
import { outcomes as historicalOutcomes } from "@/lib/research"
import { strategyLabels, strategyPlans, workspaceTo, yearOptions } from "@/lib/research-workspace"
import { AnnualView, annualValue, Holdout, NoResults, Phase4Research, Receipt, TradeReview } from "./phase4-research"
import HistoricalResearch from "./research-dashboard"
import { Backtesting } from "./research-lab-backtesting"
import { Heading, human, Picker, SimpleTable } from "./research-lab-shared"
import { Empty, Fold, Loading, Notice } from "./shared"
import { Card } from "./ui/card"
import { Input } from "./ui/input"

const historical = [
  ["reference", "Historical reference results"], ["comparison", "Strategy comparison"],
  ["configurations", "Configuration matrix"], ["visual", "Reviewed trade charts"],
  ["risk", "Costs and statistical reliability"], ["diagnostics", "Drawdown and execution diagnostics"],
] as const
const resultViews = [["annual", "Annual summary"], ["explorer", "Trade explorer"], ["advanced", "Advanced analysis"]] as const
const baseline = { scope: "historical", strategy: "", experiment: "", year: "2016", entry: "", stock: "", outcome: "" }
const outcomes: [string, string][] = [
  ["", "All outcomes"], ["win", "Win"], ["loss", "Loss"], ["flat", "Breakeven"], ["unresolved", "Unresolved"], ["rejected", "Rejected"],
]
const displayed = (Object.keys(annualMetrics) as (keyof typeof annualMetrics)[]).filter(key =>
  !["expectancy_r", "exposure", "max_drawdown", "capital_utilization", "midyear_open_positions"].includes(key))
const yearPattern = /^20(1[6-9]|2[0-5])$/

export function ResearchResults({ workspace, view, focus, dark }: { workspace: Workspace; view?: string; focus?: string; dark: boolean }) {
  const [saved, save] = usePreference("workspace-result-filters", baseline)
  const section = view ?? "annual"
  const annual = section === "annual"
  const explorer = section === "explorer" || section === "phase4-trades"
  const legacy = section === "published-annual" || section === "published-trades"
  const advanced = historical.find(([id]) => id === section)
  const archived = workspace.phases.filter(phase => phase.strategy && phase.strategy !== "data")
  const receiptId = (id: string) => "published:" + id
  const parts = focus?.split(":") ?? []
  const publicationLink = parts[0] === "published"
  const requested = publicationLink ? parts.slice(0, 2).join(":") : parts[0]
  const archiveLink = archived.find(item => item.id === requested)
  const receiptLink = workspace.experiments.find(item => receiptId(item.experiment_id) === requested)
  const linkedYear = parts[publicationLink ? 2 : 1]
  const holdings = workspace.experiments
  const scope = receiptLink || section === "phase4-trades" ? "phase4" : archiveLink ? "historical" : saved.scope
  const strategy = receiptLink?.configuration.strategy ?? archiveLink?.strategy ?? saved.strategy
  const linkedExperiment = receiptLink ? receiptId(receiptLink.experiment_id) : archiveLink?.id
  const experimentId = linkedExperiment ?? saved.experiment
  const year = linkedYear && yearPattern.test(linkedYear) ? linkedYear : saved.year
  const locked = Number(year) >= 2023
  const phaseChoices = archived.filter(phase => !strategy || phase.strategy === strategy)
  const published = holdings.filter(item => !strategy || item.configuration.strategy === strategy)
  const phase = phaseChoices.find(item => item.id === experimentId) ?? phaseChoices.find(item => item.id === "3.4A") ?? phaseChoices[0]
  const receipt = published.find(item => receiptId(item.experiment_id) === experimentId) ?? published[0]
  const current = annual || section === "published-annual" ? "annual" : explorer || section === "trades" || section === "published-trades" ? "explorer" : "advanced"
  const choices: [string, string][] = scope === "historical"
    ? phaseChoices.map(item => [item.id, item.title]) : published.map(item => [receiptId(item.experiment_id), item.title])
  const activeExperiment = (scope === "historical" ? phase?.id : receipt && receiptId(receipt.experiment_id)) ?? ""
  const entry = scope === saved.scope && !linkedExperiment ? saved.entry : ""
  const historyExecution = entry === "limit" ? "limit" : "opening"
  const change = (key: keyof typeof baseline, value: string) => {
    save(previous => ({
      ...previous, scope, strategy, experiment: activeExperiment, year,
      ...(key === "scope" ? { strategy: "", experiment: "", entry: "", outcome: "" } : {}),
      ...(key === "strategy" ? { experiment: "", entry: "" } : {}),
      [key]: value,
    }))
    if (focus && (annual || explorer)) window.location.hash = workspaceTo("results", current)
  }
  const relevantStrategies = scope === "historical" ? [...new Set(archived.map(phase => phase.strategy!))] : Object.keys(strategyPlans)
  const eligibleReceipt = receipt && (!entry || receipt.configuration.entry === entry) ? receipt : undefined
  const legacyGuide = section === "trades" ? "Historical trade explorer" : advanced?.[1]
  return <>
    <nav className="workspace-secondary" aria-label="Results views">{resultViews.map(([id, title]) =>
      <a key={id} href={workspaceTo("results", id)} aria-current={current === id ? "page" : undefined}>{title}</a>)}</nav>
    {(annual || explorer) && <>
      <Heading title={annual ? "Annual results" : "Trade explorer"} detail={scope === "phase4" ?
        "Phase 4 dynamic stock selection · approved research evidence" : "Earlier fixed-horizon studies · saved historical evidence"} />
      <div className="research-filters">
        <Picker label="Research phase" value={scope} change={value => change("scope", value)}
          options={[["historical", "Historical research"], ["phase4", "Phase 4 dynamic selection"]]} />
        <Picker label="Research year" value={year} change={value => change("year", value)} options={yearOptions} />
        <Picker label="Research strategy" value={strategy} change={value => change("strategy", value)}
          options={[["", "All strategies"], ...relevantStrategies.map(id => [id, strategyLabels[id] ?? human(id)] as [string, string])]} />
        <Picker label="Experiment" value={activeExperiment} change={value => change("experiment", value)}
          options={choices.length ? choices : [["", "No experiment available"]]} />
        <Picker label="Entry method" value={entry} change={value => change("entry", value)} options={scope === "historical"
          ? [["", "Opening reference"], ["opening", "Opening-only"], ["limit", "Resting limit"]]
          : [["", "Any entry method"], ["direct", "Direct"], ["confirmed", "Confirmed"], ["control", "Control"]]} />
      </div>
      {locked ? <Holdout year={year} /> : <>
        {(annual || scope === "phase4") && <div className="research-filters">
          <label className="research-field"><span>{annual ? "Stock for trade review" : "Stock"}</span>
            <Input value={saved.stock} placeholder="e.g. MSFT" maxLength={24} onChange={event => change("stock", event.target.value)} /></label>
          <Picker label={annual ? "Trade outcome" : "Outcome"} value={saved.outcome} change={value => change("outcome", value)}
            options={scope === "historical" ? [["", "All outcomes"], ...Object.entries(historicalOutcomes)] : outcomes} />
        </div>}
        {annual ? <>
          {scope === "historical" ? <HistoricalAnnual key={phase?.id} phase={phase} year={year} execution={historyExecution} />
            : eligibleReceipt ? <><AnnualView year={year} experiment={eligibleReceipt} /><Receipt experiment={eligibleReceipt} /></>
              : <Card className="research-panel">{holdings.length ? <Empty title="No approved results match these filters">Try another strategy, experiment or entry method.</Empty> : <NoResults />}</Card>}
          <div className="research-actions"><a className="text-link" href={linkedExperiment ? workspaceTo("results", "explorer", linkedExperiment + ":" + year) : workspaceTo("results", "explorer")}>
            Inspect trades with these filters <ArrowRight size={14} className="lab-inline" /></a></div>
          <p className="research-note">Stock and outcome filter trade records. Annual results keep the saved study totals and accounting basis.</p>
          <AdvancedLinks />
        </> : scope === "phase4" ? eligibleReceipt ?
          <TradeReview key={[eligibleReceipt.experiment_id, year, saved.stock, saved.outcome].join("/")} year={year}
            experiment={eligibleReceipt} dark={dark} stock={saved.stock} outcome={saved.outcome} /> :
          <Card className="research-panel">{holdings.length ? <Empty title="No matching approved experiment">Choose a different entry or strategy.</Empty> : <NoResults />}</Card>
          : <HistoricalExplorer key={[phase?.id, year, historyExecution].join("/")} phase={phase} year={year}
            execution={historyExecution} stock={saved.stock} outcome={saved.outcome} dark={dark}
            saveTradeFilters={(stock, outcome) => save(previous => ({ ...previous, stock, outcome }))} />}
      </>}
    </>}
    {legacy && <Phase4Research key={focus} view={section === "published-annual" ? "annual" : "trade-review"}
      focus={focus} publication={workspace} dark={dark} />}
    {section === "trades" && <HistoricalResearch section="trades" dark={dark} />}
    {(section === "advanced" || advanced) && <AdvancedLinks initiallyOpen />}
    {advanced && (section === "diagnostics" ? <Backtesting catalog={workspace} dark={dark} /> :
      <HistoricalResearch section={section} focus={focus} dark={dark} />)}
    {!annual && !explorer && !legacy && section !== "advanced" && !legacyGuide && <Empty title="Research results view unavailable">
      <a className="text-link" href={workspaceTo("results")}>Open annual results</a>
    </Empty>}
  </>
}

function AdvancedLinks({ initiallyOpen = false }: { initiallyOpen?: boolean }) {
  return <Card className="research-panel"><Fold title="Advanced analysis" initiallyOpen={initiallyOpen}>
    <div className="workspace-link-list">{historical.map(([id, title]) =>
      <a className="text-link" href={workspaceTo("results", id)} key={id}>{title}</a>)}</div>
  </Fold></Card>
}

function HistoricalAnnual({ phase, year, execution }: {
  phase?: Workspace["phases"][number]; year: string; execution: string
}) {
  const query = useLab<{ source: string; trade_source: string | null; metrics: AnnualMetrics | null }>(phase?.annual_source ?
    `/annual/${phase.id}?year=${year}&execution=${execution}` : null)
  return <Card className="research-panel">
    <Heading title={year + " results"} detail={`${phase?.title ?? "Historical research"} · Signal-year basis`} />
    {query.pending && <Loading label="Reading the saved annual summary" />}
    {query.error && <Notice error>{query.error}</Notice>}
    {query.data?.metrics ? <>
      <p className="research-note">60-session formation · five-session holding cap · {execution === "limit" ? "resting limit" : "opening-only"} · baseline modeled costs.
        Net cash expectancy is in USD per modeled share and trade.</p>
      <SimpleTable title="Historical annual results" headers={["Metric", "Saved summary"]}
        rows={displayed.map(key => [annualMetrics[key], annualValue(key, query.data?.metrics?.[key] ?? null)])} />
      <div className="research-actions">
        <a className="text-link" href={artifactUrl(query.data.source)}>Source annual summary <ArrowRight size={14} className="lab-inline" /></a>
        {query.data.trade_source && <a className="text-link" href={artifactUrl(query.data.trade_source)}>Reconciled scored trade rows</a>}
      </div>
    </> : !query.pending && !query.error && <Empty title="Annual summary unavailable">
      The saved annual summary does not cover these filters. {phase && <a className="text-link" href={workspaceTo("experiments", "archive", phase.id)}>Open the experiment’s available evidence</a>}
    </Empty>}
  </Card>
}

const indexed = {
  "3.3A.1": { study: "original", strategy: "support_bounce", entry: "opening" },
  "3.3B": { study: "original", strategy: "direct_breakout", entry: "opening" },
  "3.3C": { study: "original", strategy: "breakout_retest", entry: "opening" },
  "3.3D": { study: "original", strategy: "support_bounce" },
  "3.3D.1": { study: "original", strategy: "reversal", entry: "opening" },
  "3.4A": { study: "expanded", strategy: "support_bounce" },
  "3.5A": { study: "india", strategy: "support_bounce", entry: "opening" },
} as const

function HistoricalExplorer({ phase, year, execution, stock, outcome, saveTradeFilters, dark }: {
  phase?: Workspace["phases"][number]; year: string; execution: string; stock: string; outcome: string; dark: boolean
  saveTradeFilters: (stock: string, outcome: string) => void
}) {
  const item = phase && Object.hasOwn(indexed, phase.id) ? indexed[phase.id as keyof typeof indexed] : undefined
  if (!item || ("entry" in item && item.entry !== execution)) return <Card className="research-panel">
    <Empty title="No matching indexed trade series">The trade index cannot identify this experiment and entry scope.
      {phase && <> <a className="text-link" href={workspaceTo("experiments", "archive", phase.id)}>Inspect saved experiment evidence</a>.</>}
    </Empty>
    <a className="text-link" href={workspaceTo("results", "trades")}>Browse all indexed historical trade records</a>
  </Card>
  return <>
    <HistoricalResearch section="trades" seed={{ year, study: item.study, strategy: item.strategy, execution, stock, outcome }}
      saveTradeFilters={saveTradeFilters} dark={dark} />
    <a className="text-link" href={workspaceTo("results", "trades")}>Browse all indexed historical trade records</a>
  </>
}
