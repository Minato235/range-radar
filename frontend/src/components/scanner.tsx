import { ArrowDownUp, ArrowRight, ScanLine, SlidersHorizontal, Star } from "lucide-react"
import { useContext, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { Checkbox } from "./ui/checkbox"
import { Progress } from "./ui/progress"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "./ui/sheet"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table"
import { DocsContext, Empty, Fold, Help, Notice, SettingsFields, StatusBadge } from "./shared"
import { currencyOf, downloaded, fixed, money, percent, routeTo, STATUSES, volume, type Field, type Job, type Row, type Rules, type Snapshot, type Status } from "@/lib/radar"

export function ScanAction({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return <Button type="button" onClick={onClick} disabled={busy}><ScanLine size={16} />{busy ? "Scanning…" : "Scan market"}</Button>
}

export function ScanProgress({ job }: { job: Job }) {
  if (job.state === "failed") return <Notice error>{job.message}</Notice>
  if (job.state === "complete") return <span className="sr-only" role="status">Scan complete</span>
  return <div className="scan-progress">
    <div className="scan-progress-copy">
      <span role="status">{job.done ? "Scanning market" : job.message}</span>
      {job.total > 0 && <span>{job.done} / {job.total} checked</span>}
    </div>
    <Progress aria-label="Scan progress" value={job.total ? 100 * job.done / job.total : null} />
  </div>
}

export function RangeMarker({ value }: { value: number | null }) {
  if (value === null) return <span className="muted">—</span>
  const position = Math.max(0, Math.min(100, value)) + "%"
  return <span className="range-inline" aria-label={percent(value) + " of price range"}>
    <span className="range-track" aria-hidden="true"><i style={{ left: position }} /></span><span>{percent(value)}</span>
  </span>
}

const columns = [
  ["rank", "Rank", "rank"], ["symbol", "Symbol", "symbol"], ["status", "Status", "setup-status"],
  ["quality", "Quality", "range-quality"], ["position", "Price range", "range-position"], ["volume", "Avg. volume", "average-daily-volume"],
  ["width", "Width", "range-width"], ["support_touches", "Touches S / R", "touches"], ["review", "Support", "support-integrity"],
  ["coverage", "Data", "data-coverage"],
] as const
type Column = typeof columns[number][0]

function sortValue(row: Row, key: Column) {
  return key === "review" ? row.review?.state ?? null : row[key]
}

export function ScannerTable({ snapshot, selected, onSelect, watched, statuses, onStatuses }: {
  snapshot: Snapshot
  selected: string
  onSelect: (symbol: string) => void
  watched: string[]
  statuses: Status[]
  onStatuses: (value: Status[]) => void
}) {
  const [sort, setSort] = useState<{ key: Column; asc: boolean }>({ key: "rank", asc: true })
  const rows = useMemo(() => snapshot.rows.filter(row => statuses.includes(row.status)).sort((a, b) => {
    const first = sortValue(a, sort.key)
    const second = sortValue(b, sort.key)
    if (first === second) return a.symbol.localeCompare(b.symbol)
    if (first === null) return 1
    if (second === null) return -1
    const result = typeof first === "number" && typeof second === "number" ? first - second : String(first).localeCompare(String(second))
    return sort.asc ? result : -result
  }), [snapshot.rows, sort, statuses])

  return <Card className="screener-card">
    <div className="screener-top">
      <div className="section-title"><h2>Ranked results</h2><span className="count">{rows.length}</span></div>
      <div className="status-filters">
        {STATUSES.map(status => <label key={status}>
          <Checkbox checked={statuses.includes(status)} onCheckedChange={checked => onStatuses(checked ? [...statuses, status] : statuses.filter(item => item !== status))} />{status}
        </label>)}
        <Help topic="glossary/result-visibility" />
      </div>
    </div>
    {rows.length ? <div className="screener-scroll">
      <Table className="screener-table">
        <TableHeader><TableRow>{columns.map(([key, label, topic]) => <TableHead key={key} aria-sort={sort.key === key ? sort.asc ? "ascending" : "descending" : undefined}>
          <div className="column-head">
            <button type="button" onClick={() => setSort(current => ({ key, asc: current.key === key ? !current.asc : !["quality", "volume", "width"].includes(key) }))}>{label}<ArrowDownUp size={11} /></button>
            <Help topic={"glossary/" + topic} />
          </div>
        </TableHead>)}</TableRow></TableHeader>
        <TableBody>{rows.map(row => <TableRow key={row.symbol} data-state={selected === row.symbol ? "selected" : undefined}>
          <TableCell className="muted">{row.rank ?? "—"}</TableCell>
          <TableCell>
            <button className="symbol" onClick={() => onSelect(row.symbol)} aria-pressed={selected === row.symbol}>
              {row.symbol}{watched.includes(row.symbol) && <Star size={12} aria-label="Saved" className="saved-star" />}
            </button>
          </TableCell>
          <TableCell><StatusBadge status={row.status} /></TableCell>
          <TableCell>{row.quality ?? "—"}</TableCell>
          <TableCell><RangeMarker value={row.position} /></TableCell>
          <TableCell>{volume(row.volume)}</TableCell>
          <TableCell>{percent(row.width)}</TableCell>
          <TableCell>{row.support_touches === null ? "—" : row.support_touches + " / " + row.resistance_touches}</TableCell>
          <TableCell className="muted">{row.review?.state ?? "—"}</TableCell>
          <TableCell className={row.coverage === "Complete" ? "muted" : "conditional"}>{row.coverage}</TableCell>
        </TableRow>)}</TableBody>
      </Table>
    </div> : <Empty title="No matching results">Change the visible statuses or adjust the scan filters.</Empty>}
    <StatusLegend />
    {(snapshot.coverage.Complete ?? 0) < snapshot.rows.length && <div className="data-details">
      <Fold title="Data coverage details">
        <p className="muted">{(["Complete", "Stale", "Missing", "Incomplete"] as const).map(status => (snapshot.coverage[status] ?? 0) + " " + status.toLowerCase()).join(" · ")}</p>
        <ul>{snapshot.rows.filter(row => row.coverage !== "Complete").map(row => <li key={row.symbol}><b>{row.symbol}</b> · {row.coverage_detail}</li>)}</ul>
      </Fold>
    </div>}
  </Card>
}

export function StatusLegend() {
  const docs = useContext(DocsContext)
  return <div className="status-legend" aria-label="Status legend">
    {STATUSES.map(status => {
      const slug = status.toLowerCase()
      const section = docs.trading_rules?.sections[slug]
      return <div key={status}>
        <a href={routeTo("learn", "trading_rules", slug)}><StatusBadge status={status} /></a>
        {section && <span>{section.definition}</span>}
      </div>
    })}
  </div>
}

export function ScanFilters({ fields, rules, onChange, refresh, onRefresh, onSubmit, busy, open, setOpen, defaults, onReset, error }: {
  fields: Field[]
  rules: Rules
  onChange: (key: string, value: number) => void
  refresh: boolean
  onRefresh: (value: boolean) => void
  onSubmit: () => Promise<boolean>
  busy: boolean
  open: boolean
  setOpen: (value: boolean) => void
  defaults: Rules
  onReset: (defaults: Rules) => void
  error: string
}) {
  const [validating, setValidating] = useState(false)
  async function submit(event: FormEvent) {
    event.preventDefault()
    setValidating(true)
    try {
      if (await onSubmit()) setOpen(false)
    } finally {
      setValidating(false)
    }
  }
  return <Sheet open={open} onOpenChange={setOpen}>
    <SheetTrigger asChild><Button variant="outline"><SlidersHorizontal size={15} /> Filters</Button></SheetTrigger>
    <SheetContent className="filter-sheet">
      <SheetHeader><SheetTitle>Scan filters</SheetTitle><SheetDescription>Settings apply to the next market scan.</SheetDescription></SheetHeader>
      <form onSubmit={submit} className="filter-form">
        {error && <Notice error>{error}</Notice>}
        <SettingsFields fields={fields.slice(0, 5)} values={rules} onChange={onChange} />
        <Fold title="Advanced range rules"><SettingsFields fields={fields.slice(5)} values={rules} onChange={onChange} /></Fold>
        <div className="field-with-help"><label><Checkbox checked={refresh} onCheckedChange={value => onRefresh(value === true)} /> Refresh cached bars this scan</label><Help topic="methodology/refresh-cached-price-bars" /></div>
        <div className="filter-footer">
          <Button variant="outline" type="button" onClick={() => onReset(defaults)}>Reset filters</Button>
          <Button type="submit" disabled={busy || validating}><ScanLine size={16} /> Scan market</Button>
        </div>
      </form>
    </SheetContent>
  </Sheet>
}

export function SplitWorkspace({ left, right, split, onSplit }: {
  left: ReactNode; right: ReactNode; split: number; onSplit: (value: number) => void
}) {
  const container = useRef<HTMLDivElement>(null)
  const clamp = (value: number) => Math.min(66, Math.max(34, Math.round(value)))
  const move = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
    const bounds = container.current?.getBoundingClientRect()
    if (bounds) onSplit(clamp(100 * (event.clientX - bounds.left) / bounds.width))
  }
  return <div className="split-workspace" ref={container} style={{ "--split": split + "%" } as React.CSSProperties}>
    <div>{left}</div>
    <div className="split-handle" role="separator" tabIndex={0} aria-label="Resize scanner and chart panels" aria-orientation="vertical"
      aria-valuemin={34} aria-valuemax={66} aria-valuenow={split}
      onPointerDown={event => event.currentTarget.setPointerCapture(event.pointerId)} onPointerMove={move}
      onKeyDown={event => {
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          event.preventDefault()
          onSplit(clamp(split + (event.key === "ArrowLeft" ? -2 : 2)))
        }
        if (event.key === "Home" || event.key === "End") {
          event.preventDefault()
          onSplit(event.key === "Home" ? 34 : 66)
        }
      }}><span /></div>
    <div>{right}</div>
  </div>
}

export function Watchlist({ members, rows, onWatch, pending }: {
  members: { symbol: string; name: string }[]
  rows: Row[]
  onWatch: (symbol: string, value: boolean) => void
  pending: string | null
}) {
  const bySymbol = new Map(rows.map(row => [row.symbol, row]))
  return <section>
    <div className="page-heading"><div><h1>Watchlist</h1><p>Saved stocks for your next review.</p></div><Help topic="glossary/personal-watchlist" /></div>
    {members.length ? <Card className="watchlist-card"><Table><TableHeader><TableRow>
      <TableHead>Symbol</TableHead><TableHead>Scan status</TableHead><TableHead>Close</TableHead><TableHead>Quality</TableHead><TableHead><span className="sr-only">Actions</span></TableHead>
    </TableRow></TableHeader><TableBody>{members.map(member => {
      const row = bySymbol.get(member.symbol)
      return <TableRow key={member.symbol}><TableCell>
        <a className="watchlist-symbol" href={routeTo("stock", member.symbol)}><b>{member.symbol}</b> <span>{member.name}</span><ArrowRight size={14} /></a>
      </TableCell><TableCell>{row ? <StatusBadge status={row.status} /> : "—"}</TableCell><TableCell>{money(row?.close ?? null, currencyOf(member.symbol))}</TableCell><TableCell>{fixed(row?.quality ?? null, 0)}</TableCell><TableCell>
        <Button variant="ghost" size="sm" disabled={pending === member.symbol} onClick={() => onWatch(member.symbol, false)} aria-label={"Remove " + member.symbol + " from watchlist"}><Star size={16} className="saved-star" /></Button>
      </TableCell></TableRow>
    })}</TableBody></Table></Card> : <Empty title="Your watchlist is empty"><a className="text-link" href={routeTo("scanner")}>Browse the market scanner</a> to save a stock.</Empty>}
  </section>
}

export function SnapshotLabel({ snapshot, timeZone }: { snapshot: Snapshot; timeZone?: string }) {
  return <span className="snapshot-label">Last successful scan <b>{downloaded(snapshot.finished_at, timeZone)}</b> <span>·</span> Session <b>{snapshot.session}</b></span>
}
