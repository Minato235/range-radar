import { Download } from "lucide-react"
import { useId, useState, type FormEvent, type ReactNode } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { FigureChart } from "./chart"
import { Empty, Loading, Notice } from "./shared"
import { Badge } from "./ui/badge"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { Input } from "./ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table"
import { int, routeTo, type Figure } from "@/lib/radar"
import { artifactUrl, number, statusLabels, tableKey, useLab, type Row, type Status, type TableData } from "@/lib/research-lab"

export const labTo = (section: string, ...args: string[]) => routeTo("research-lab", section, ...args)
export const human = (value: string) => value.replaceAll("_", " ").replace(/^./, first => first.toUpperCase())
export const count = (value: number | null | undefined) => value == null ? "—" : int.format(value)
export const percent = (value: number | null, digits = 1) => value == null ? "—" : (value * 100).toFixed(digits) + "%"
export const preferredMetrics = ["formation", "cap", "execution", "scenario", "arm", "strategy", "signals", "fills", "scored_trades", "unresolved_trades", "win_rate", "average_realized_r", "net_expectancy", "profit_factor"]

export function Heading({ title, detail }: { title: string; detail?: string }) {
  return <div className="research-heading"><h2>{title}</h2>{detail && <p>{detail}</p>}</div>
}

export function Stat({ title, value, detail }: { title: string; value: ReactNode; detail?: string }) {
  return <Card className="research-stat"><span>{title}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</Card>
}

export function StatusBadge({ status }: { status: Status }) {
  return <Badge variant="outline" className={`lab-status lab-status-${status}`}>{statusLabels[status]}</Badge>
}

export function Picker({ label, options, value, change }: {
  label: string; options: (string | [string, string])[]; value: string; change: (value: string) => void
}) {
  const id = useId()
  return <div className="research-field"><label htmlFor={id}>{label}</label><select id={id} value={value} onChange={event => change(event.target.value)}>
    {options.map(option => {
      const [key, name] = typeof option === "string" ? [option, human(option)] : option
      return <option key={key} value={key}>{name}</option>
    })}
  </select></div>
}

export function Markdown({ source }: { source: string }) {
  return <div className="markdown lab-markdown"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{
    a: ({ href, children }) => {
      const relative = href?.match(/^([a-z_]+)\.md(?:#(.*))?$/)
      const document = relative?.[1]
      const appDoc = document && ["research", "architecture", "methodology", "trading_rules", "glossary", "changelog"].includes(document)
      const target = appDoc && relative ? routeTo("learn", document, ...(relative[2] ? [relative[2]] : [])) : href
      return <a href={target} target={href?.startsWith("https://") ? "_blank" : undefined} rel="noreferrer">{children}</a>
    },
  }}>{source}</ReactMarkdown></div>
}

export function SimpleTable({ title, headers, rows }: { title: string; headers: string[]; rows: ReactNode[][] }) {
  return <div className="research-scroll lab-scroll" tabIndex={0} role="region" aria-label={title + " table container"}>
    <Table aria-label={title}><TableHeader><TableRow>{headers.map(name => <TableHead key={name} scope="col">{name}</TableHead>)}</TableRow></TableHeader>
      <TableBody>{rows.map((row, ix) => <TableRow key={ix}>{row.map((value, index) => <TableCell key={index}>{value ?? "—"}</TableCell>)}</TableRow>)}</TableBody></Table>
  </div>
}

export function formatCell(value: string | null, column: string) {
  if (value == null || value === "") return "—"
  const numeric = number(value)
  if (numeric == null) return value
  if (column.includes("win_rate") || column === "coverage" || column === "protective_stop_frequency") return percent(numeric)
  if (column === "year" || column === "signal_year") return value
  return Number.isInteger(numeric) ? count(numeric) : new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 }).format(numeric)
}

export function TableExplorer({ id, title, preferred, initial = {} }: {
  id: string; title: string; preferred?: string[]; initial?: Record<string, string>
}) {
  const [filters, setFilters] = useState(initial)
  const [search, setSearch] = useState("")
  const [searchTerm, setSearchTerm] = useState("")
  const [page, setPage] = useState(1)
  const [all, setAll] = useState(false)
  const [lastData, setLastData] = useState<TableData>()
  const query = useLab<TableData>(tableKey(id, filters, page, 18, search))
  if (query.data && lastData !== query.data) setLastData(query.data)
  const data = query.data ?? lastData
  const columns = data?.columns ?? []
  const selected = preferred?.filter(column => columns.includes(column)) ?? []
  const visible = all ? columns : selected.length ? selected : columns.slice(0, 12)
  const choices = Object.entries(data?.options ?? {})

  function submit(event: FormEvent) {
    event.preventDefault()
    setPage(1)
    setSearch(searchTerm.trim())
  }

  return <div className="lab-stack">
    <div className="lab-split"><h3>{title}</h3><Button variant="outline" size="sm" asChild><a href={artifactUrl(id)}><Download size={14} /> Download CSV</a></Button></div>
    <form className="lab-search" onSubmit={submit}>
      <Input aria-label="Search table rows" placeholder="Search table rows" value={searchTerm} onChange={event => setSearchTerm(event.target.value)} />
      <Button variant="outline" type="submit">Search</Button>
    </form>
    {choices.length > 0 && <div className="research-filters">{choices.map(([key, values]) => <Picker key={key} label={human(key)}
      options={[["", "All"], ...values]} value={filters[key] ?? ""} change={value => {
        setFilters(previous => ({ ...previous, [key]: value })); setPage(1)
      }} />)}</div>}
    {query.pending && <Loading label="Reading saved rows" />}
    {query.error && <Notice error>{query.error}</Notice>}
    {query.data && <>
      <div className="lab-split"><p className="research-note" role="status">{count(query.data.total)} matching rows</p>
        {visible.length < columns.length || all ? <Button variant="ghost" size="sm" onClick={() => setAll(value => !value)}>{all ? "Show key columns" : "Show all columns"}</Button> : null}</div>
      {query.data.rows.length ? <SimpleTable title={title} headers={visible.map(human)} rows={query.data.rows.map(row => visible.map(column =>
        <span className="lab-cell" title={row[column] ?? undefined}>{formatCell(row[column], column)}</span>))} />
        : <Empty title="No saved rows match">Change a filter or search term.</Empty>}
      {query.data.total > 18 && <div className="research-actions research-pagination">
        <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage(value => value - 1)}>Previous</Button>
        <span className="research-note">Page {page} of {Math.ceil(query.data.total / 18)}</span>
        <Button variant="outline" size="sm" disabled={page * 18 >= query.data.total} onClick={() => setPage(value => value + 1)}>Next</Button>
      </div>}
    </>}
  </div>
}

export function Plot({ title, figure, dark, revision }: { title: string; figure: Figure; dark: boolean; revision: string }) {
  return <div className="lab-chart"><FigureChart figure={figure} symbol={title} asOf={revision} dark={dark} description={title + " chart"} /></div>
}

export const baseLayout = { margin: { l: 56, r: 12, t: 12, b: 60 }, showlegend: false }
export const pointValues = (rows: Row[], column: string) => rows.map(row => number(row[column]))
