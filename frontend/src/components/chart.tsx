import { Maximize2, Minimize2, RefreshCcw } from "lucide-react"
import { memo, useEffect, useRef, useState } from "react"
import { Button } from "./ui/button"
import { Fold, Loading, Notice } from "./shared"
import { currencyOf, errorMessage, money, type Analysis, type Figure, type Prices, type Shape } from "@/lib/radar"

type PlotlyClient = {
  react: (element: HTMLDivElement, data: Figure["data"], layout: Figure["layout"], config: Record<string, unknown>) => Promise<void>
  purge: (element: HTMLDivElement) => void
  Plots: { resize: (element: HTMLDivElement) => Promise<void> }
}

let library: Promise<PlotlyClient> | undefined
export function getPlotly() {
  if (!library) library = new Promise<PlotlyClient>((resolve, reject) => {
    const script = document.createElement("script")
    script.src = "/api/plotly.js"
    script.onload = () => resolve((window as typeof window & { Plotly: PlotlyClient }).Plotly)
    script.onerror = () => {
      script.remove()
      library = undefined
      reject(new Error("The local Plotly library could not be loaded."))
    }
    document.head.appendChild(script)
  })
  return library
}

function scenarioShapes(shapes: Shape[], scenario: Prices, colors: Record<keyof Prices, string>, currency: string) {
  const levels = Object.entries(scenario) as [keyof Prices, number][]
  // Replace the saved "Hyp. entry $10.00" style lines in any currency, but keep "Hyp. entry band".
  const saved = (name: string | undefined, key: string) => Boolean(name && new RegExp("^Hyp\\. " + key + " [^\\s\\d]?\\d").test(name))
  return [
    ...shapes.filter(shape => !levels.some(([key]) => saved(shape.name, key))),
    ...levels.map(([key, price]) => ({
      name: "Hyp. " + key + " " + money(price, currency), type: "line", xref: "x domain", yref: "y",
      x0: 0, x1: 1, y0: price, y1: price, line: { color: colors[key], dash: "dash", width: 1 },
    })),
  ]
}

export const PriceChart = memo(function PriceChart({ analysis, scenario, trades, dark }: {
  analysis: Analysis; scenario: Prices | null; trades: boolean; dark: boolean
}) {
  return <FigureChart figure={analysis.figure} symbol={analysis.row.symbol} asOf={analysis.as_of}
    scenario={scenario} trades={trades} dark={dark} colors={analysis.trade_colors} />
})

export const FigureChart = memo(function FigureChart({ figure, symbol, asOf, scenario = null, trades = false, dark, colors, historical = false, description }: {
  figure: Figure | null; symbol: string; asOf: string | null; scenario?: Prices | null; trades?: boolean
  dark: boolean; colors?: Record<keyof Prices, string>; historical?: boolean; description?: string
}) {
  const frame = useRef<HTMLDivElement>(null)
  const plot = useRef<HTMLDivElement>(null)
  const [mode, setMode] = useState<"native" | "overlay" | null>(null)
  const [reset, setReset] = useState(0)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState("")
  const [smallChart, setSmallChart] = useState(() => historical && matchMedia("(max-width: 760px)").matches)
  const revision = symbol + ":" + asOf + ":" + reset
  const palette = dark ? { paper: "#202020", text: "#bdbdbd", grid: "#383838" } : { paper: "#ffffff", text: "#525550", grid: "#e5e6e1" }

  useEffect(() => {
    if (!historical) return
    const media = matchMedia("(max-width: 760px)")
    const update = () => setSmallChart(media.matches)
    update()
    media.addEventListener("change", update)
    return () => media.removeEventListener("change", update)
  }, [historical])

  useEffect(() => {
    const element = plot.current
    if (!element || !figure) return
    let active = true
    const resize = new ResizeObserver(() => {
      if (element.clientWidth && element.clientHeight) {
        void getPlotly().then(client => {
          if (active && element.classList.contains("js-plotly-plot")) return client.Plots.resize(element)
        }).catch(() => undefined)
      }
    })
    resize.observe(element)
    return () => { active = false; resize.disconnect(); void library?.then(client => client.purge(element)).catch(() => undefined) }
  // The same element remains mounted while layers and scenario values change.
  }, [Boolean(figure)])

  useEffect(() => {
    const element = plot.current
    if (!element || !figure) return
    let active = true
    const layout = { ...figure.layout }
    delete layout.template
    delete layout.height
    layout.autosize = true
    layout.paper_bgcolor = palette.paper
    layout.plot_bgcolor = palette.paper
    layout.font = { color: palette.text, family: "system-ui, sans-serif", size: 11 }
    layout.uirevision = revision
    layout.hoverlabel = { bgcolor: palette.paper, bordercolor: palette.grid, font: { color: palette.text } }
    for (const axis of ["xaxis", "xaxis2", "yaxis", "yaxis2"]) {
      layout[axis] = { ...(layout[axis] as object), gridcolor: palette.grid, linecolor: palette.grid }
    }
    if (smallChart) {
      layout.showlegend = false
      layout.margin = { l: 8, r: 42, t: 24, b: 30 }
      layout.yaxis2 = { ...(layout.yaxis2 as object), nticks: 3, title: { text: "" } }
    }
    if (scenario && trades && colors) {
      layout.shapes = scenarioShapes(layout.shapes ?? [], scenario, colors, currencyOf(symbol))
      const yAxis = layout.yaxis as { range?: [number, number]; uirevision?: string }
      if (yAxis.range) {
        const prices = Object.values(scenario)
        const low = Math.min(yAxis.range[0], ...prices)
        const high = Math.max(yAxis.range[1], ...prices)
        if (low !== yAxis.range[0] || high !== yAxis.range[1]) {
          const pad = (high - low) * 0.04
          yAxis.range = [Math.max(0, low - pad), high + pad]
          yAxis.uirevision = revision + ":" + low + ":" + high
        }
      }
    }
    getPlotly().then(client => {
      if (active) return client.react(element, figure.data, layout, { scrollZoom: true, responsive: true, displaylogo: false })
    }).then(() => {
      if (active) { setReady(true); setError("") }
    }).catch(error => { if (active) setError(errorMessage(error)) })
    return () => { active = false }
  }, [figure, scenario, trades, colors, palette.paper, palette.text, palette.grid, revision, smallChart])

  useEffect(() => {
    function onFullscreenChange() {
      if (!document.fullscreenElement) setMode(previous => previous === "native" ? null : previous)
    }
    function onEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setMode(previous => previous === "overlay" ? null : previous)
    }
    document.addEventListener("fullscreenchange", onFullscreenChange)
    window.addEventListener("keydown", onEscape)
    return () => {
      document.removeEventListener("fullscreenchange", onFullscreenChange)
      window.removeEventListener("keydown", onEscape)
    }
  }, [])

  async function fullscreen() {
    if (mode === "native" && document.fullscreenElement) await document.exitFullscreen()
    else if (mode) setMode(null)
    else if (frame.current?.requestFullscreen) {
      try { await frame.current.requestFullscreen(); setMode("native") } catch { setMode("overlay") }
    } else setMode("overlay")
  }

  if (!figure) return null
  const labels = smallChart ? [...new Set([
    ...figure.data.filter(trace => trace.showlegend !== false).map(trace => trace.name),
    ...(figure.layout.shapes ?? []).filter(shape => shape.showlegend).map(shape => shape.name),
  ].filter((value): value is string => typeof value === "string"))] : []
  return <div className={"chart-frame" + (mode ? " chart-fullscreen" : "") + (mode === "overlay" ? " chart-overlay" : "")} ref={frame}>
    <div className="chart-toolbar">
      <span><b>{symbol}</b> {!description && <span>· Daily candles and volume</span>}</span>
      <div>
        <Button size="icon-sm" variant="ghost" aria-label="Reset chart view" onClick={() => setReset(value => value + 1)}><RefreshCcw size={14} /></Button>
        <Button size="icon-sm" variant="ghost" aria-label={mode ? "Exit full screen chart" : "Full screen chart"} onClick={() => void fullscreen()}>{mode ? <Minimize2 size={16} /> : <Maximize2 size={16} />}</Button>
      </div>
    </div>
    {error && <Notice error>{error}</Notice>}
    {!ready && !error && <Loading label="Loading interactive chart" />}
    <div className={"plot-area" + (!ready ? " plot-loading" : "")}>
      <div ref={plot} className="plot-inner" aria-label={description ?? symbol + " candlestick and volume chart"} />
    </div>
    {!mode && labels.length > 0 && <Fold title="Chart legend">
      <ul className="research-chart-legend">{labels.map(label => <li key={label}>{label}</li>)}</ul>
    </Fold>}
  </div>
})
