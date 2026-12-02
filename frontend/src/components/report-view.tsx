import { ArrowDownUp, ChartBar } from "lucide-react"
import { useEffect, useId, useMemo, useRef, useState } from "react"
import { getPlotly } from "./chart"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { fixed, type Figure } from "@/lib/radar"

// Minimal shape of the HTML syntax tree that react-markdown passes to custom components.
export type TreeNode = { type: string; tagName?: string; value?: string; children?: TreeNode[] }
export type ParsedTable = { headers: string[]; rows: string[][] }

const CATEGORY = /^(formation|cap|scenario|execution|strategy|cohort|symbol|outcome|dimension|regime or year|policy|formation\/cap|signal)$/i
const R_COLUMN = /(^|\b)(realized|mean|average|avg\.?) r$/i
const SIGNED = /(\$|\bR\b|\bnet\b|difference|expectancy)/i
const UNSIGNED = /(cost|friction)/i
const TRADES = /^(closed|fills|distinct fills|trades|n)$/i

export function parseNumber(text: string): number | null {
  const value = text.trim().replace(/[−–]/g, "-").replace(/[$,]/g, "").replace(/(%|R)$/, "")
  return /^[-+]?\d*\.?\d+$/.test(value) ? Number(value) : null
}

function text(node: TreeNode): string {
  return node.type === "text" ? node.value ?? "" : (node.children ?? []).map(text).join("")
}

function find(node: TreeNode, tag: string): TreeNode[] {
  if (node.tagName === tag) return [node]
  return (node.children ?? []).flatMap(child => find(child, tag))
}

export function tableFromTree(node: TreeNode): ParsedTable {
  const lines = find(node, "tr").map(row => (row.children ?? []).filter(cell => cell.tagName === "th" || cell.tagName === "td").map(cell => text(cell).trim()))
  return { headers: lines[0] ?? [], rows: lines.slice(1) }
}

export function tablesFromMarkdown(markdown: string): ParsedTable[] {
  const tables: ParsedTable[] = []
  let block: string[][] = []
  const flush = () => {
    if (block.length >= 2) tables.push({ headers: block[0], rows: block.slice(2) })
    block = []
  }
  for (const line of markdown.split("\n")) {
    if (/^\s*\|.*\|\s*$/.test(line)) block.push(line.trim().slice(1, -1).split("|").map(cell => cell.trim()))
    else flush()
  }
  flush()
  return tables
}

function labelColumns({ headers, rows }: ParsedTable) {
  const columns: number[] = []
  for (let index = 0; index < headers.length; index++) {
    const textual = rows.every(row => parseNumber(row[index] ?? "") === null)
    if (CATEGORY.test(headers[index]) || (textual && index === columns.length)) columns.push(index)
    else break
  }
  return columns.length ? columns : [0]
}

function rowLabel(row: string[], columns: number[]) {
  return columns.map(index => row[index]).filter(Boolean).join(" · ")
}

function numericColumns(table: ParsedTable, labels: number[]) {
  return table.headers.map((_, index) => index).filter(index => !labels.includes(index) && !CATEGORY.test(table.headers[index]) &&
    table.rows.some(row => parseNumber(row[index] ?? "") !== null))
}

function defaultColumn(table: ParsedTable, columns: number[]) {
  return columns.find(index => R_COLUMN.test(table.headers[index])) ??
    columns.find(index => /net/i.test(table.headers[index])) ?? columns[0]
}

function signClass(header: string, cell: string) {
  if (!SIGNED.test(header) || UNSIGNED.test(header)) return undefined
  const value = parseNumber(cell)
  return value == null || value === 0 ? undefined : value > 0 ? "positive" : "negative"
}

export function ReportSummary({ markdown }: { markdown: string }) {
  const summary = useMemo(() => {
    // Only configuration tables, where each row is one formation setup, describe setups.
    const table = tablesFromMarkdown(markdown).find(item => item.headers.some(header => /^formation$/i.test(header)) &&
      item.headers.some(header => R_COLUMN.test(header)))
    if (!table) return null
    const labels = labelColumns(table)
    const r = table.headers.findIndex(header => R_COLUMN.test(header))
    const trades = table.headers.findIndex(header => TRADES.test(header))
    const scored = table.rows.map(row => ({ label: rowLabel(row, labels), value: parseNumber(row[r] ?? "") }))
      .filter((row): row is { label: string; value: number } => row.value !== null)
    const best = scored.reduce<typeof scored[number] | null>((top, row) => !top || row.value > top.value ? row : top, null)
    const most = trades < 0 ? null : Math.max(0, ...table.rows.map(row => parseNumber(row[trades] ?? "") ?? 0))
    return { header: table.headers[r], setups: table.rows.length, scored: scored.length, losing: scored.filter(row => row.value < 0).length, best, most, tradesHeader: table.headers[trades] }
  }, [markdown])
  if (!summary) return null
  return <div className="research-stats report-summary" aria-label="Report summary">
    <Card className="research-stat"><span>Setups tested</span><strong>{summary.setups}</strong><small>{summary.scored} with closed trades</small></Card>
    <Card className="research-stat"><span>Best setup by {summary.header}</span>
      <strong className={summary.best ? summary.best.value > 0 ? "positive" : summary.best.value < 0 ? "negative" : "" : ""}>{summary.best ? fixed(summary.best.value, 2) + "R" : "—"}</strong>
      <small>{summary.best?.label ?? "No setup had closed trades"}</small></Card>
    <Card className="research-stat"><span>Losing setups</span><strong className={summary.losing ? "negative" : ""}>{summary.scored ? `${summary.losing} / ${summary.scored}` : "—"}</strong><small>{summary.header} below zero</small></Card>
    <Card className="research-stat"><span>Most trades in one setup</span><strong>{summary.most ?? "—"}</strong><small>{summary.tradesHeader ? summary.tradesHeader + ". Setups share entries, so totals would double count" : "Not reported"}</small></Card>
  </div>
}

export function ReportTable({ node, dark }: { node?: TreeNode; dark: boolean }) {
  const table = useMemo(() => node ? tableFromTree(node) : { headers: [], rows: [] }, [node])
  const labels = useMemo(() => labelColumns(table), [table])
  const numeric = useMemo(() => numericColumns(table, labels), [table, labels])
  const [sort, setSort] = useState<{ column: number; asc: boolean } | null>(null)
  const [chart, setChart] = useState(false)
  const [column, setColumn] = useState(() => defaultColumn(table, numeric))
  const selectId = useId()
  const rows = useMemo(() => {
    if (!sort) return table.rows
    return [...table.rows].sort((a, b) => {
      const [x, y] = [a[sort.column] ?? "", b[sort.column] ?? ""]
      const [first, second] = [parseNumber(x), parseNumber(y)]
      if (first !== null && second !== null) return sort.asc ? first - second : second - first
      if (first !== null) return -1
      if (second !== null) return 1
      return sort.asc ? x.localeCompare(y) : y.localeCompare(x)
    })
  }, [table, sort])
  const chartable = numeric.length > 0 && table.rows.length >= 2
  const chartLabels = useMemo(() => rows.map(row => rowLabel(row, labels)), [rows, labels])
  const chartValues = useMemo(() => rows.map(row => parseNumber(row[column] ?? "")), [rows, column])

  return <div className="report-table">
    {chartable && <div className="report-table-tools">
      <Button size="sm" variant="outline" aria-pressed={chart} onClick={() => setChart(value => !value)}><ChartBar size={14} /> {chart ? "Hide chart" : "Show chart"}</Button>
      {chart && <label className="research-field report-column" htmlFor={selectId}>Chart column
        <select id={selectId} value={column} onChange={event => setColumn(Number(event.target.value))}>
          {numeric.map(index => <option key={index} value={index}>{table.headers[index]}</option>)}
        </select></label>}
    </div>}
    {chart && chartable && <BarChart labels={chartLabels} values={chartValues}
      title={table.headers[column]} signed={SIGNED.test(table.headers[column]) && !UNSIGNED.test(table.headers[column])} dark={dark} />}
    <div className="markdown-table report-scroll" tabIndex={0} role="region" aria-label="Report table">
      <table>
        <thead><tr>{table.headers.map((header, index) => {
          const active = sort?.column === index
          return <th key={index} aria-sort={active ? sort.asc ? "ascending" : "descending" : undefined} className={numeric.includes(index) ? "numeric" : undefined}>
            <button type="button" onClick={() => setSort(current => ({ column: index, asc: current?.column === index ? !current.asc : !numeric.includes(index) }))}>
              {header}<ArrowDownUp size={11} aria-hidden="true" /></button>
          </th>
        })}</tr></thead>
        <tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{table.headers.map((header, index) =>
          <td key={index} className={[numeric.includes(index) ? "numeric" : "", signClass(header, row[index] ?? "") ?? ""].join(" ").trim() || undefined}>{row[index] ?? ""}</td>)}</tr>)}</tbody>
      </table>
    </div>
  </div>
}

function BarChart({ labels, values, title, signed, dark }: { labels: string[]; values: (number | null)[]; title: string; signed: boolean; dark: boolean }) {
  const element = useRef<HTMLDivElement>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    const plot = element.current
    if (!plot) return
    let active = true
    const style = getComputedStyle(document.documentElement)
    const color = (name: string) => style.getPropertyValue(name).trim()
    const neutral = color("--target")
    const data: Figure["data"] = [{
      type: "bar", orientation: "h", y: labels, x: values,
      marker: { color: values.map(value => !signed || value == null ? neutral : value >= 0 ? color("--positive") : color("--negative")) },
      hovertemplate: "%{y}<br>" + title + ": %{x}<extra></extra>",
    }]
    const layout: Figure["layout"] = {
      autosize: true, height: Math.max(180, labels.length * 24 + 60), margin: { l: 10, r: 16, t: 10, b: 36 },
      paper_bgcolor: color("--card"), plot_bgcolor: color("--card"),
      font: { color: color("--secondary-text"), family: "system-ui, sans-serif", size: 11 },
      xaxis: { title: { text: title }, gridcolor: color("--border"), zerolinecolor: color("--quiet"), automargin: true },
      yaxis: { autorange: "reversed", automargin: true, type: "category" },
    }
    getPlotly().then(client => { if (active) return client.react(plot, data, layout, { displayModeBar: false, responsive: true }) })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : String(reason)) })
    return () => { active = false }
  }, [labels, values, title, signed, dark])
  useEffect(() => () => { const plot = element.current; if (plot) void getPlotly().then(client => client.purge(plot)).catch(() => undefined) }, [])
  return <>
    {error && <p className="research-note negative">{error}</p>}
    <div ref={element} className="report-chart" role="img" aria-label={`Bar chart of ${title} by setup`} />
  </>
}
