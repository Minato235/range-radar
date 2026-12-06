import { ArrowRight, CalendarDays, ChartCandlestick, CircleGauge, Radar } from "lucide-react"
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { SimulatorPage, StockAnalysis } from "@/components/analysis"
import { Navigation } from "@/components/navigation"
import { ScanAction, ScanFilters, ScanProgress, ScannerTable, SnapshotLabel, SplitWorkspace, Watchlist } from "@/components/scanner"
import { DocsContext, Empty, Help, Loading, Notice, SourceStrip } from "@/components/shared"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { NumberTicker } from "@/components/ui/number-ticker"
import { TooltipProvider } from "@/components/ui/tooltip"
import { currencyOf, errorMessage, jsonRequest, marketOf, request, routeTo, STATUSES, usePreference, useRoute, type Bootstrap, type MarketKey, type Docs, type Job, type Layers, type Member, type Rules, type Snapshot, type Source, type Status, type Theme } from "@/lib/radar"

const Learn = lazy(() => import("@/components/learn"))
const ResearchDashboard = lazy(() => import("@/components/research-dashboard"))
const ResearchLab = lazy(() => import("@/components/research-lab"))
const destinations = ["overview", "scanner", "stock", "watchlist", "simulator", "learn", "backtesting", "research-lab"]

export function App() {
  const [data, setData] = useState<Bootstrap | null>(null)
  const [docs, setDocs] = useState<Docs>({})
  const [docsError, setDocsError] = useState("")
  const [loadError, setLoadError] = useState("")
  const [actionError, setActionError] = useState("")
  const [job, setJob] = useState<Job | null>(null)
  const [scanStarting, setScanStarting] = useState(false)
  const [watchPending, setWatchPending] = useState<string | null>(null)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [selected, setSelected] = useState("")
  const [systemDark, setSystemDark] = useState(() => matchMedia("(prefers-color-scheme: dark)").matches)
  const [theme, setTheme] = usePreference<Theme>("theme", "Dark")
  const [marketPref, setMarketPref] = usePreference<MarketKey>("market", "us")
  const market: MarketKey = marketPref === "in" ? "in" : "us"
  // Each market keeps its own scan filters. The US filters keep their original storage key.
  const [usScanPrefs, setUsScanPrefs] = usePreference<Rules>("scan-rules", {})
  const [inScanPrefs, setInScanPrefs] = usePreference<Rules>("scan-rules-in", {})
  const [scanPrefs, setScanPrefs] = market === "in" ? [inScanPrefs, setInScanPrefs] : [usScanPrefs, setUsScanPrefs]
  const [setupPrefs, setSetupPrefs] = usePreference<Rules>("setup-rules", {})
  const [layerPrefs, setLayerPrefs] = usePreference<Partial<Layers>>("chart-layers", {})
  const [statuses, setStatuses] = usePreference<Status[]>("statuses", ["Watch", "Wait"])
  const [split, setSplit] = usePreference("scanner-split", 55)
  const [refresh, setRefresh] = useState(false)
  const [route, arg1, arg2] = useRoute()
  const page = destinations.includes(route) ? route : "scanner"
  const dark = theme === "Dark" || (theme === "System" && systemDark)
  const busy = scanStarting || job?.state === "running"

  const reload = useCallback(async () => {
    try {
      const value = await request<Bootstrap>("bootstrap?market=" + market)
      setData(value)
      setJob(value.job)
      setLoadError("")
    } catch (error) {
      setLoadError(errorMessage(error))
    }
  }, [market])

  function chooseMarket(value: MarketKey) {
    if (value === market) return
    setData(null)
    setJob(null)
    setSelected("")
    setActionError("")
    setMarketPref(value)
  }

  useEffect(() => {
    void reload()
    const controller = new AbortController()
    request<Docs>("docs", { signal: controller.signal }).then(setDocs).catch(error => {
      if (!controller.signal.aborted) setDocsError(errorMessage(error))
    })
    return () => controller.abort()
  }, [reload])

  const running = job?.state === "running"
  const runningId = running ? job?.id : null
  useEffect(() => {
    if (!runningId) return
    let active = true
    let timer = 0
    async function poll() {
      try {
        const value = await request<Job | null>("scan?market=" + market)
        if (!active) return
        if (value?.state === "running") {
          setActionError(previous => previous.startsWith("Scan progress is temporarily unavailable.") ? "" : previous)
          setJob(value)
          timer = window.setTimeout(poll, 600)
        } else if (value?.state === "failed") {
          setJob(value)
        } else {
          setJob(value)
          await reload()
        }
      } catch (error) {
        if (active) {
          setActionError("Scan progress is temporarily unavailable. " + errorMessage(error))
          timer = window.setTimeout(poll, 1600)
        }
      }
    }
    timer = window.setTimeout(poll, 300)
    return () => { active = false; window.clearTimeout(timer) }
  }, [runningId, reload, market])

  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)")
    const update = () => setSystemDark(media.matches)
    media.addEventListener("change", update)
    return () => media.removeEventListener("change", update)
  }, [])
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark)
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#101010" : "#f7f7f5")
  }, [dark])
  useEffect(() => { if (page !== "learn") window.scrollTo(0, 0) }, [page, arg1])

  useEffect(() => {
    const update = () => {
      if (document.visibilityState !== "visible") return
      void request<Source>("source?market=" + market).then(source => setData(previous => {
        if (!previous || previous.market.key !== source.market) return previous
        if (!previous.snapshot) return { ...previous, source }
        const displayed = previous.source
        return { ...previous, source: {
          ...displayed, latest_session: source.latest_session,
          freshness: previous.snapshot.session !== source.latest_session ? "Stale scan" : displayed.freshness,
        } }
      })).catch(() => undefined)
    }
    const timer = window.setInterval(update, 60_000)
    document.addEventListener("visibilitychange", update)
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", update) }
  }, [market])

  const snapshot = data?.snapshot || null
  const rows = snapshot?.rows ?? []
  const visibleDefault = rows.find(row => statuses.includes(row.status))?.symbol
  const selectedSymbol = rows.some(row => row.symbol === selected) ? selected : visibleDefault ?? ""
  const activeSymbol = page === "stock" ? arg1 || selectedSymbol : selectedSymbol
  const scanRules = { ...data?.defaults.scan, ...scanPrefs }
  const setupRules = useMemo(() => ({ ...data?.defaults.setup, ...setupPrefs }), [data?.defaults.setup, setupPrefs])
  const layers = useMemo(() => ({ ...data?.defaults.layers, ...layerPrefs }) as Layers, [data?.defaults.layers, layerPrefs])
  const instrumentProps = {
    snapshotId: snapshot?.id, latestSession: data?.source.latest_session ?? undefined, setupRules, layers,
    setLayer: (key: keyof Layers, value: boolean) => setLayerPrefs(previous => ({ ...previous, [key]: value })),
    setRule: (key: string, value: number) => setSetupPrefs(previous => ({ ...previous, [key]: value })),
    fields: data?.fields.setup ?? [], dark,
  }

  async function startScan() {
    if (busy) return false
    setActionError("")
    if (Object.values(scanRules).some(value => !Number.isFinite(value))) {
      setActionError("Enter a value for every scan setting.")
      return false
    }
    setScanStarting(true)
    try {
      const value = await request<Job>("scan", jsonRequest({ rules: scanRules, refresh, market }))
      setJob(value)
      setRefresh(false)
      return true
    } catch (error) {
      setActionError(errorMessage(error))
      return false
    } finally { setScanStarting(false) }
  }

  async function watch(symbol: string, watched: boolean) {
    setWatchPending(symbol)
    setActionError("")
    try {
      const list = await request<Member[]>("watchlist/" + encodeURIComponent(symbol), jsonRequest({ watched }, "PUT"))
      setData(previous => previous && { ...previous, watchlist: list })
    } catch (error) { setActionError(errorMessage(error)) }
    finally { setWatchPending(null) }
  }

  const isWatched = (symbol: string) => Boolean(data?.watchlist.some(member => member.symbol === symbol))
  // A stock from the other market (opened from search or the watchlist) is analyzed without this market's scan.
  const scanFor = (symbol: string) => symbol && marketOf(symbol) === market ? snapshot?.id : undefined
  const analysis = (symbol: string, compact = false) => <StockAnalysis key={(scanFor(symbol) ?? "cache") + ":" + symbol}
    {...instrumentProps} snapshotId={scanFor(symbol)} latestSession={scanFor(symbol) ? data?.source.latest_session ?? undefined : undefined} symbol={symbol} compact={compact} watched={isWatched(symbol)}
    watchBusy={watchPending === symbol} onWatch={value => void watch(symbol, value)} />
  function selectFromScanner(symbol: string) {
    setSelected(symbol)
    if (matchMedia("(max-width: 1020px)").matches) {
      document.getElementById("scanner-analysis")?.scrollIntoView({ block: "start" })
    }
  }

  return <DocsContext.Provider value={docs}>
    <TooltipProvider delayDuration={300}>
      <div className="app-shell">
        <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById("main-content")?.focus() }}>Skip to content</a>
        <Navigation page={page} members={data?.symbols ?? []} theme={theme} setTheme={setTheme} dark={dark} symbol={activeSymbol || arg1 || ""} />
        <main id="main-content" tabIndex={-1}>
          {loadError && <Notice error>{loadError} <Button variant="outline" size="sm" onClick={() => void reload()}>Retry connection</Button></Notice>}
          {actionError && !filtersOpen && <Notice error>{actionError}</Notice>}
          {docsError && page === "learn" && <Notice error={true}>{docsError}</Notice>}
          {!data && !loadError && <Loading label="Loading saved market scan" />}
          {data && <>
            {(page === "overview" || page === "scanner") && <>
              <div className="page-heading">
                <div><h1>{page === "overview" ? "Market overview" : "Market Scanner"}</h1><p>{data.market.index_name} · Daily range research</p></div>
                <div className="page-actions">
                  <label className="market-select">Market
                    <select aria-label="Market" value={market} disabled={busy} onChange={event => chooseMarket(event.target.value as MarketKey)}>
                      {data.markets.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}
                    </select>
                  </label>
                  <ScanFilters fields={data.fields.scan} rules={scanRules} onChange={(key, value) => setScanPrefs(previous => ({ ...previous, [key]: value }))}
                    refresh={refresh} onRefresh={setRefresh} onSubmit={startScan} busy={busy} open={filtersOpen} setOpen={value => {setActionError(""); setFiltersOpen(value)}}
                    defaults={data.defaults.scan} onReset={() => {setScanPrefs({}); setRefresh(false); setActionError("")}} error={actionError} />
                  <ScanAction onClick={() => {void startScan()}} busy={busy} />
                </div>
              </div>
              <SourceStrip source={data.source} />
              {job && <ScanProgress job={job} />}
              {snapshot?.note && <Notice>{snapshot.note}</Notice>}
              {page === "overview" && <Overview snapshot={snapshot} onStatuses={setStatuses} timeZone={data.market.timezone} />}
              {page === "scanner" && (snapshot ? <>
                <div className="snapshot-meta"><SnapshotLabel snapshot={snapshot} timeZone={data.market.timezone} /><Help topic="glossary/scan-summary" /></div>
                <SplitWorkspace split={split} onSplit={setSplit} left={<ScannerTable snapshot={snapshot}
                  selected={selectedSymbol} onSelect={selectFromScanner} watched={data.watchlist.map(member => member.symbol)}
                  statuses={statuses} onStatuses={setStatuses} />} right={<div id="scanner-analysis">{analysis(selectedSymbol, true)}</div>} />
              </> : <Card className="first-scan"><Empty title="Run your first market scan">
                Saved results will appear here. Range Radar reuses locally cached bars, when available.
              </Empty></Card>)}
            </>}
            {page === "stock" && <section>
              <div className="page-heading"><div><h1>Stock Analysis</h1><p>Daily price structure and hypothetical setups</p></div>
                {activeSymbol && <Button variant="outline" asChild><a href={routeTo("scanner")}>Market Scanner</a></Button>}
              </div>
              {analysis(activeSymbol)}
            </section>}
            {page === "watchlist" && <Watchlist members={data.watchlist} rows={rows} onWatch={(symbol, value) => void watch(symbol, value)} pending={watchPending} />}
            {page === "simulator" && <SimulatorPage key={(arg1 || "") + ":" + (arg2 || "") + ":" + (snapshot?.id || "")}
              symbol={arg1} asOf={arg2} snapshotId={scanFor(arg1 || "")} setupRules={setupRules}
              currency={arg1 ? currencyOf(arg1) : data.market.currency} />}
            {page === "learn" && !docsError && <Suspense fallback={<Loading label="Loading documentation" />}><Learn docs={docs} documentId={arg1} sectionId={arg2} /></Suspense>}
            {page === "backtesting" && <Suspense fallback={<Loading label="Loading historical research" />}>
              <ResearchDashboard section={arg1} focus={arg2} dark={dark} />
            </Suspense>}
            {page === "research-lab" && <Suspense fallback={<Loading label="Loading Research Lab" />}>
              <ResearchLab section={arg1} focus={arg2} dark={dark} />
            </Suspense>}
          </>}
        </main>
        <footer className="app-footer"><span><Radar size={14} /> Range Radar</span><span>Local research · Hypothetical trade scenarios</span></footer>
      </div>
    </TooltipProvider>
  </DocsContext.Provider>
}

const overviewFilters: Status[][] = [[...STATUSES], ["Watch"], ["Wait"], ["Reject"]]

function Overview({ snapshot, onStatuses, timeZone }: { snapshot: Snapshot | null; onStatuses: (value: Status[]) => void; timeZone: string }) {
  const values = [snapshot?.rows.length ?? 0, snapshot?.counts.Watch ?? 0, snapshot?.counts.Wait ?? 0, snapshot?.counts.Reject ?? 0]
  const previous = useRef(values)
  const starts = useRef(values)
  const activeSnapshot = useRef(snapshot?.id)
  if (activeSnapshot.current !== snapshot?.id) {
    starts.current = previous.current
    previous.current = values
    activeSnapshot.current = snapshot?.id
  }
  const labels = ["Stocks scanned", "Watch", "Wait", "Reject"]
  return <section className="overview">
    {snapshot ? <>
      <div className="snapshot-meta"><SnapshotLabel snapshot={snapshot} timeZone={timeZone} /><Help topic="glossary/scan-summary" /></div>
      <div className="overview-stats">{labels.map((label, index) => <a key={label} className="overview-stat-link" href={routeTo("scanner")}
        onClick={() => onStatuses(overviewFilters[index])} aria-label={`${label}: ${values[index]} stocks. Open in Market Scanner`}>
        <Card className={"overview-stat overview-stat-" + index}>
          <p>{label}<ArrowRight size={15} aria-hidden="true" /></p>
          <strong aria-hidden="true"><NumberTicker key={snapshot.id} value={values[index]} startValue={starts.current[index]} aria-hidden="true" /></strong>
        </Card>
      </a>)}</div>
      <div className="overview-links">
        <a href={routeTo("scanner")}><CircleGauge size={19} /><span><b>Ranked screener</b><small>Review stocks from the last completed scan</small></span><ArrowRight size={16} /></a>
        <a href={routeTo("stock", snapshot.rows.find(row => row.status !== "Reject")?.symbol || snapshot.rows[0]?.symbol || "")}>
          <ChartCandlestick size={19} /><span><b>Stock analysis</b><small>Review price structure and trade levels</small></span><ArrowRight size={16} /></a>
      </div>
    </> : <Card className="first-scan"><Empty title="No completed scan"><CalendarDays size={15} /> Run a market scan to populate the overview.</Empty></Card>}
  </section>
}
