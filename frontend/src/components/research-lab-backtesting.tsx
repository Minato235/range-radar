import { ArrowUpRight } from "lucide-react"
import { useState, type FormEvent } from "react"
import { Empty, Loading, Notice } from "./shared"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { Input } from "./ui/input"
import { routeTo } from "@/lib/radar"
import { number, tableKey, useLab, type Catalog, type TableData, type TradeSeries } from "@/lib/research-lab"
import { baseLayout, count, formatCell, Heading, human, percent, Picker, Plot, SimpleTable } from "./research-lab-shared"

const arms: [string, string][] = [
  ["baseline", "Approved baseline"], ["support_recovery", "Support recovery"], ["selling_pressure", "Selling pressure"],
  ["risk_formula_floor", "Formula stop · floor target"], ["risk_formula_center", "Formula stop · center target"],
  ["risk_structure_floor", "Structure stop · floor target"], ["risk_structure_center", "Structure stop · center target"], ["combined", "Combined"],
]
const costs: [string, string][] = [["baseline", "Baseline"], ["higher", "Higher costs"], ["high", "High costs"], ["exclude_intraday", "Exclude intraday fills"]]
const executions: [string, string][] = [["opening", "Opening-only"], ["limit", "Resting limit"]]
const holding = ["3", "5", "7", "10", "15", "21"]
const seriesNames: Record<string, string> = { expanded: "Expanded support bounce", integrity: "Range integrity experiments", regimes: "Market regime ledgers", reversal: "Original support bounce · reversal study" }
const slices = {
  symbol: { title: "Stock", file: "range-integrity-by-stock.csv", group: "symbol" },
  sector: { title: "Sector", file: "range-integrity-by-sector.csv", group: "sector" },
  year: { title: "Year", file: "range-integrity-by-year.csv", group: "signal_year" },
  regime: { title: "Market or stock condition", file: "market-regime-diagnosis/summary.csv", group: "group" },
}
const metrics: [string, string][] = [["win_rate", "Win rate"], ["net_expectancy", "Net dollars per trade"],
  ["average_realized_r", "Mean net realized R"], ["profit_factor", "Profit factor"], ["scored_trades", "Scored trades"]]

export function Backtesting({ catalog, dark }: { catalog: Catalog; dark: boolean }) {
  const source = catalog.series[0]
  const available = new Set(catalog.phases.flatMap(phase => phase.files.map(file => file.id)))
  return <>
    <Heading title="Backtesting results" detail="Explore saved daily replays by configuration. Each view keeps strategy, execution, costs and sample partition distinct." />
    {source ? <TradeCharts sources={catalog.series} initial={source} dark={dark} /> : <Empty title="No local trade series">Saved reports and published trade explorers can still be opened when available.</Empty>}
    <GroupCharts available={available} dark={dark} />
    <Card className="research-panel">
      <Heading title="Trade records and visual reviews" detail="Open the existing dated trade explorer or inspect the reviewed BMY and SLB cases." />
      <div className="research-actions">
        <Button asChild variant="outline" size="sm"><a href={routeTo("backtesting", "trades")}>Trade explorer <ArrowUpRight size={14} /></a></Button>
        <Button asChild variant="outline" size="sm"><a href={routeTo("backtesting", "visual")}>Reviewed trade charts <ArrowUpRight size={14} /></a></Button>
        <Button asChild variant="outline" size="sm"><a href={routeTo("backtesting", "risk")}>Risk and reliability <ArrowUpRight size={14} /></a></Button>
      </div>
    </Card>
  </>
}

function TradeCharts({ sources, initial, dark }: { sources: string[]; initial: string; dark: boolean }) {
  const [source, setSource] = useState(initial)
  const [formation, setFormation] = useState("60")
  const [cap, setCap] = useState("5")
  const [execution, setExecution] = useState("opening")
  const [arm, setArm] = useState("baseline")
  const [cost, setCost] = useState("baseline")
  const [partition, setPartition] = useState("training")
  const [input, setInput] = useState("")
  const [symbol, setSymbol] = useState("")
  const [chart, setChart] = useState("cumulative_r")
  const query = new URLSearchParams({ formation, cap, execution, arm, scenario: cost, partition, symbol })
  const key = `/series/${source}?${query}`
  const results = useLab<TradeSeries>(key)
  const data = results.data
  const isDistribution = chart === "returns"
  const title = chart === "cumulative_r" ? "Cumulative realized R" : chart === "drawdown_r" ? "Drawdown in R" : "Realized R distribution"
  const color = chart === "drawdown_r" ? "#db7864" : "#0aa889"
  const revision = `${key}/${chart}`

  function submit(event: FormEvent) {
    event.preventDefault()
    setSymbol(input.trim().toUpperCase())
  }

  return <Card className="research-panel">
    <div className="lab-section-heading"><Heading title="Historical trade performance" detail="Saved scored trades, ordered and grouped by exit date. The cumulative curve and drawdown use summed per-trade R without a shared-capital simulation." />
      <Picker label="Chart" options={[["cumulative_r", "Cumulative R"], ["drawdown_r", "Drawdown"], ["returns", "Return distribution"]]} value={chart} change={setChart} /></div>
    <div className="research-filters">
      <Picker label="Trade source" options={sources.map(name => [name, seriesNames[name]])} value={source} change={value => {
        setSource(value); setArm("baseline"); setExecution("opening"); setCost("baseline"); setPartition("training")
      }} />
      <Picker label="Formation sessions" options={["40", "60"]} value={formation} change={setFormation} />
      <Picker label="Holding cap" options={holding} value={cap} change={setCap} />
      {source !== "reversal" && <Picker label="Execution" options={executions} value={execution} change={setExecution} />}
      {["integrity", "regimes"].includes(source) && <Picker label="Strategy arm" options={source === "regimes" ? arms.slice(0, 2) : arms} value={arm} change={setArm} />}
      {source === "regimes" && <>
        <Picker label="Partition" options={[["training", "2016–2020 training"], ["validation", "2021–2022 reused for diagnosis"]]} value={partition} change={setPartition} />
        <Picker label="Transaction costs" options={costs} value={cost} change={setCost} />
      </>}
    </div>
    <form className="lab-search" onSubmit={submit}>
      <Input aria-label="Chart symbol" placeholder="Filter by ticker (optional)" value={input} maxLength={16} onChange={event => setInput(event.target.value)} />
      <Button type="submit" variant="outline">Apply ticker</Button>
    </form>
    {results.pending && <Loading label="Reading saved trade outcomes" />}
    {results.error && <Notice error>{results.error}</Notice>}
    {data?.trades ? <>
      <div className="research-chart-facts"><span>{count(data.trades)} scored trades</span><span>{percent(data.win_rate)} win rate</span><span>Exploratory{symbol ? ` · ${symbol}` : ""}</span></div>
      <Plot title={title} revision={revision} dark={dark} figure={{ data: [isDistribution ? {
        type: "histogram", x: data.returns, marker: { color }, hovertemplate: "%{x}<br>%{y} trades<extra></extra>",
      } : {
        type: "scatter", mode: data.curve.length === 1 ? "markers" : "lines", x: data.curve.map(point => point.date),
        y: data.curve.map(point => chart === "drawdown_r" ? point.drawdown_r : point.cumulative_r),
        line: { color, width: 2 }, fill: "tozeroy", fillcolor: chart === "drawdown_r" ? "rgba(219,120,100,.14)" : "rgba(10,168,137,.11)",
        hovertemplate: "%{x|%Y-%m-%d}<br>%{y:.2f}R<extra></extra>",
      }], layout: { ...baseLayout, xaxis: { title: { text: isDistribution ? "Net realized R per trade" : "Modeled exit date" } },
        yaxis: { title: { text: isDistribution ? "Trades" : "R" }, rangemode: "tozero" } } }} />
    </> : data && <Empty title="No scored outcomes for this selection">The original experiment reports retain empty and rejected cases.</Empty>}
  </Card>
}

function GroupCharts({ available, dark }: { available: Set<string>; dark: boolean }) {
  const sections = Object.entries(slices).filter(([, item]) => available.has(item.file))
  const [dimension, setDimension] = useState(sections[0]?.[0] ?? "")
  const [metric, setMetric] = useState("average_realized_r")
  const [formation, setFormation] = useState("60")
  const [cap, setCap] = useState("5")
  const [execution, setExecution] = useState("opening")
  const [arm, setArm] = useState("baseline")
  const [axis, setAxis] = useState("market_direction")
  const [partition, setPartition] = useState("training")
  const [cost, setCost] = useState("baseline")
  const chosen = slices[dimension as keyof typeof slices]
  const regime = dimension === "regime"
  const filters = { formation, cap, execution, arm, scenario: regime ? cost : "baseline", ...(regime ? { axis, partition } : {}) }
  const key = chosen ? tableKey(chosen.file, filters, 1, 250) : null
  const result = useLab<TableData>(key)
  if (!chosen) return null
  const field = regime ? ({ average_realized_r: "mean_r", net_expectancy: "expectancy", scored_trades: "trades" }[metric] ?? metric) : metric
  const rows = result.data?.rows ?? []
  const data = rows.filter(row => number(row[field]) != null)
  const short = metrics.find(item => item[0] === metric)?.[1] ?? metric
  const tradeCount = regime ? "trades" : "scored_trades"
  return <Card className="research-panel">
    <Heading title="Results by stock, year and regime" detail={regime ? "Reported regime groups are descriptive. The periods are shown separately." : "Saved 2016–2020 range integrity breakdowns at baseline costs."} />
    <div className="research-filters">
      <Picker label="Group results by" options={sections.map(([name, item]) => [name, item.title])} value={dimension} change={value => {setDimension(value); setArm("baseline")}} />
      <Picker label="Metric" options={metrics} value={metric} change={setMetric} />
      <Picker label="Formation length" options={["40", "60"]} value={formation} change={setFormation} />
      <Picker label="Cap in sessions" options={holding} value={cap} change={setCap} />
      <Picker label="Entry policy" options={executions} value={execution} change={setExecution} />
      <Picker label="Comparison arm" options={regime ? arms.slice(0, 2) : arms} value={arm} change={setArm} />
      {regime && <>
        <Picker label="Regime classification" options={["market_direction", "market_volatility", "stock_direction", "stock_volatility", "market_cross", "year", "overall"]} value={axis} change={setAxis} />
        <Picker label="Regime partition" options={[["training", "2016–2020 training"], ["validation", "2021–2022 exploratory diagnosis"]]} value={partition} change={setPartition} />
        <Picker label="Regime costs" options={costs} value={cost} change={setCost} />
      </>}
    </div>
    {result.pending && <Loading label="Loading saved performance groups" />}
    {result.error && <Notice error>{result.error}</Notice>}
    {data.length > 0 && <Plot title={`${short} by ${chosen.title.toLowerCase()}`} dark={dark} revision={`${key}/${field}`} figure={{ data: [{
      type: "bar", x: data.map(row => row[chosen.group]), y: data.map(row => number(row[field])), customdata: data.map(row => row[tradeCount]),
      marker: { color: data.map(row => (number(row[field]) ?? 0) < 0 ? "#db7864" : "#0aa889") },
      hovertemplate: field === "win_rate" ? "%{x}<br>%{y:.1%}<br>%{customdata} trades<extra></extra>" : "%{x}<br>%{y:.3g}<br>%{customdata} trades<extra></extra>",
    }], layout: { ...baseLayout, xaxis: { type: "category", automargin: true, nticks: 12 }, yaxis: { tickformat: field === "win_rate" ? ".0%" : undefined } } }} />}
    {rows.length ? <SimpleTable title="Performance groups" headers={[chosen.title, "Scored trades", short, ...(regime ? ["Sparse sample"] : [])]}
      rows={rows.map(row => [row[chosen.group], formatCell(row[tradeCount], tradeCount), formatCell(row[field], field), ...(regime ? [human(row.sparse ?? "")] : [])])} />
      : result.data && <Empty title="No groups for this configuration">Choose a different partition, arm or execution assumption.</Empty>}
  </Card>
}
