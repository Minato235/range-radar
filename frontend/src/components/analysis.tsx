import { ArrowUpRight, ChartCandlestick, Star } from "lucide-react"
import { useEffect, useState } from "react"
import { Card } from "./ui/card"
import { Button } from "./ui/button"
import { Checkbox } from "./ui/checkbox"
import { Label } from "./ui/label"
import { Empty, Fold, Help, Loading, Notice, SettingsFields, SourceStrip, StatusBadge } from "./shared"
import { RangeMarker } from "./scanner"
import { PriceChart } from "./chart"
import { TradeSimulator } from "./simulator"
import { currencyOf, errorMessage, fixed, jsonRequest, money, percent, request, routeTo, volume, type Analysis, type Field, type Layers, type Metrics, type Prices, type Rules } from "@/lib/radar"

const cache = new Map<string, Analysis>()
const layerLabels: Record<keyof Layers, string> = {
  patterns: "Patterns", zones: "Zones", trendlines: "Trendlines", pivots: "Pivots",
  trade_levels: "Trade levels", detailed: "Technical annotations",
}

export function StockAnalysis({ symbol, snapshotId, latestSession, setupRules, layers, setLayer, setRule, fields, dark, watched, onWatch, watchBusy, compact = false }: {
  symbol: string
  snapshotId?: string
  latestSession?: string
  setupRules: Rules
  layers: Layers
  setLayer: (key: keyof Layers, value: boolean) => void
  setRule: (key: string, value: number) => void
  fields: Field[]
  dark: boolean
  watched: boolean
  onWatch: (value: boolean) => void
  watchBusy: boolean
  compact?: boolean
}) {
  const [asOf, setAsOf] = useState("")
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [scenario, setScenario] = useState<Prices | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [showSimulator, setShowSimulator] = useState(false)

  useEffect(() => {
    if (!symbol) return
    const body = { symbol, snapshot_id: snapshotId, as_of: asOf || null, layers, setup_rules: setupRules }
    const key = JSON.stringify(body)
    const cached = cache.get(key)
    if (cached) {
      setAnalysis(cached)
      setBusy(false)
      setError("")
      return
    }
    const controller = new AbortController()
    setBusy(true)
    const timer = window.setTimeout(() => {
      request<Analysis>("analysis", jsonRequest(body, "POST", controller.signal)).then(value => {
        if (controller.signal.aborted) return
        if (cache.size >= 32) cache.delete(cache.keys().next().value!)
        cache.set(key, value)
        setAnalysis(value)
        setError("")
      }).catch(failure => {
        if (!controller.signal.aborted) setError(errorMessage(failure))
      }).finally(() => { if (!controller.signal.aborted) setBusy(false) })
    }, asOf ? 100 : 0)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [symbol, snapshotId, asOf, layers, setupRules, attempt])

  if (!symbol) return <Card><Empty title="Select a stock">Choose a scanner result or use global search.</Empty></Card>
  if (!analysis) return <Card className="analysis-panel">
    {error ? <><Notice error>{error}</Notice><Button variant="outline" onClick={() => setAttempt(value => value + 1)}>Retry</Button></>
      : <Loading label={"Loading " + symbol + " analysis"} />}
  </Card>

  const { row, setup, figure, scanner_metrics: metrics } = analysis
  const source = latestSession && latestSession > (analysis.source.latest_session ?? "")
    ? { ...analysis.source, latest_session: latestSession, freshness: "Stale data" } : analysis.source
  const levels = setup?.levels
  const currency = currencyOf(row.symbol)
  const simulatorKey = symbol + ":" + analysis.as_of + ":" + (levels ? [levels.entry, levels.target, levels.stop].join(":") : "manual")
  return <Card className={"analysis-panel" + (compact ? " compact-analysis" : "")}>
    <div className="analysis-header">
      <div>
        <div className="section-title"><h2>{row.symbol}</h2><StatusBadge status={row.status} /></div>
        <p className="muted">{row.name}</p>
      </div>
      <div className="analysis-actions">
        <Button size="icon-sm" variant="outline" aria-pressed={watched} disabled={watchBusy}
          aria-label={watched ? "Remove from watchlist" : "Add to watchlist"} onClick={() => onWatch(!watched)}><Star className={watched ? "saved-star" : ""} size={16} /></Button>
        {compact && <Button asChild size="icon-sm" variant="outline"><a href={routeTo("stock", row.symbol)} aria-label="Open stock analysis"><ArrowUpRight size={16} /></a></Button>}
      </div>
    </div>
    {!compact && <SourceStrip source={source} />}
    <div className="analysis-metrics">
      <div><span>Last close</span><strong>{money(row.close, currency)}</strong></div>
      <div><span>Range quality <Help topic="glossary/range-quality" /></span><strong>{row.quality ?? "—"}{row.quality !== null && <small> / 100</small>}</strong></div>
      <div><span>Avg. volume <Help topic="glossary/average-daily-volume" /></span><strong>{volume(row.volume)}</strong></div>
    </div>
    {metrics && <div className="analysis-range">
      <div><span>Support <b>{money(metrics.support.center, currency)}</b></span><RangeMarker value={metrics.position_pct} />
        <span>Resistance <b>{money(metrics.resistance.center, currency)}</b></span></div>
      <p className="muted">Width {percent(metrics.width_pct)} · Touches {metrics.support.touches.length} / {metrics.resistance.touches.length} · {metrics.alternations} side changes · {percent(metrics.containment_pct)} contained</p>
    </div>}
    {row.coverage !== "Complete" && <Notice>{row.coverage} data · {row.coverage_detail}{figure && " Only available bars are shown."}</Notice>}
    {error && <Notice error>{error}</Notice>}
    {figure ? <>
      <div className="chart-controls">
        {row.coverage === "Complete" && <div className="replay-control"><Label htmlFor={"session-" + (compact ? "preview" : "analysis")}>Analyze through</Label>
          <select id={"session-" + (compact ? "preview" : "analysis")} value={asOf || analysis.sessions.at(-1)} onChange={event => {setAsOf(event.target.value); setScenario(null)}}>
            {analysis.sessions.map(session => <option value={session} key={session}>{session}</option>)}
          </select>
        </div>}
        {busy && <span className="chart-updating" role="status">Updating chart…</span>}
      </div>
      <PriceChart analysis={analysis} scenario={scenario} trades={layers.trade_levels} dark={dark} />
      {layers.trade_levels && (scenario || levels) && <div className="overlay-legend" aria-label="Hypothetical trade levels">
        <span>Hypothetical</span><span className="positive">Entry {money((scenario || levels)!.entry, currency)}</span>
        <span className="target">Target {money((scenario || levels)!.target, currency)}</span><span className="negative">Stop {money((scenario || levels)!.stop, currency)}</span>
      </div>}
      <Fold title="Chart overlays">
        <div className="layer-controls">
          {(Object.keys(layerLabels) as (keyof Layers)[]).map(key => <label key={key}>
            <Checkbox checked={layers[key]} onCheckedChange={value => setLayer(key, value === true)} /> {layerLabels[key]}
          </label>)}
          <Help topic="glossary/daily-ohlcv" /><Help topic="glossary/support-and-resistance" />
        </div>
      </Fold>
    </> : <Empty title="No price bars in the local cache">Run a market scan to check available history.</Empty>}
    <div className="setup-summary">
      <p><strong>Scanner</strong> · {row.reason}</p>
      {row.review && !row.reason.includes(row.review.summary) && <p>{row.review.summary}</p>}
      {setup && <>
        <div className="section-title"><ChartCandlestick size={16} /><h3>{setup.pattern}</h3><StatusBadge status={setup.status} /><Help topic="methodology/visual-setup-replay" /></div>
        <p>{setup.reason}</p>
        {setup.review && setup.review.summary !== row.review?.summary && !setup.reason.includes(setup.review.summary) && <p>{setup.review.summary}</p>}
        <p><strong>Confirmation</strong> · {setup.confirmation}</p>
        <p><strong>Invalidation</strong> · {setup.invalidation}</p>
      </>}
    </div>
    {metrics && <Fold title="Scanner quality breakdown"><QualityBreakdown metrics={metrics} /></Fold>}
    {layers.detailed && setup?.metrics && <Fold title="Setup quality breakdown" initiallyOpen><QualityBreakdown metrics={setup.metrics} /></Fold>}
    {row.coverage === "Complete" && <Fold title="Setup settings"><SettingsFields fields={fields} values={setupRules} onChange={setRule} /></Fold>}
    {figure && <>
      <div className="analysis-footer">
        <Button variant="outline" aria-expanded={showSimulator} onClick={() => {
          if (showSimulator) setScenario(null)
          setShowSimulator(value => !value)
        }}>{showSimulator ? "Hide simulator" : "Open inline simulator"}</Button>
        {levels && <Button variant="ghost" asChild><a href={routeTo("simulator", symbol, analysis.as_of || "")}>Open simulator page <ArrowUpRight size={14} /></a></Button>}
      </div>
      {showSimulator && <TradeSimulator key={simulatorKey} initial={levels} onScenario={setScenario} currency={currency} compact />}
    </>}
  </Card>
}

function QualityBreakdown({ metrics }: { metrics: Metrics }) {
  const points = metrics.score_breakdown
  return <div className="quality-breakdown">
    <table><thead><tr><th>Component</th><th>Observed</th><th>Points</th></tr></thead>
      <tbody>{[
        ["Close containment", percent(metrics.containment_pct), points.containment, 40],
        ["Side changes", metrics.alternations, points.alternations, 25],
        ["Touches on weaker side", Math.min(metrics.support.touches.length, metrics.resistance.touches.length), points.balanced_touches, 15],
        ["Trend ratio", fixed(metrics.trend_ratio, 3), points.trend, 20],
      ].map(([name, observed, value, max]) => <tr key={name}><td>{name}</td><td>{observed}</td><td>{fixed(Number(value), 3)} / {max}</td></tr>)}</tbody>
    </table>
    <p>Unrounded total {fixed(metrics.raw_quality, 3)} · Rounded quality {metrics.quality}/100</p>
    <a className="text-link" href={routeTo("learn", "methodology", "quality-and-candidate-selection")}>Formulas and qualification gates</a>
  </div>
}

export function SimulatorPage({ symbol, asOf, snapshotId, setupRules, currency }: {
  symbol?: string; asOf?: string; snapshotId?: string; setupRules: Rules; currency: string
}) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    if (!symbol) return
    const controller = new AbortController()
    request<Analysis>("analysis", jsonRequest({ symbol, as_of: asOf || null, snapshot_id: snapshotId, setup_rules: setupRules }, "POST", controller.signal))
      .then(value => { if (!controller.signal.aborted) setAnalysis(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure)) })
    return () => controller.abort()
  }, [symbol, asOf, snapshotId, setupRules])
  return <section>
    <div className="page-heading"><div><h1>Trade Simulator</h1><p>{symbol ? symbol + (asOf ? " · " + asOf : "") : "Research a hypothetical long scenario."}</p></div>
      {symbol && <Button variant="outline" asChild><a href={routeTo("stock", symbol)}>Back to analysis</a></Button>}
    </div>
    {error && <Notice error>{error}</Notice>}
    {symbol && !analysis && !error ? <Loading label="Loading the setup levels" /> : <TradeSimulator initial={analysis?.setup?.levels} currency={symbol ? currencyOf(symbol) : currency} />}
  </section>
}
