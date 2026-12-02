import { useEffect, useState } from "react"
import { Calculator } from "lucide-react"
import { Card } from "./ui/card"
import { CurrencyInput } from "./ui/currency-input"
import { Progress } from "./ui/progress"
import { Help, Notice } from "./shared"
import { currencySymbol, errorMessage, fixed, int, jsonRequest, money, request, type Levels, type Prices, type Scenario } from "@/lib/radar"

type Inputs = Record<keyof Prices | "budget", string>

export function TradeSimulator({ initial, onScenario, compact = false, currency = "USD" }: {
  initial?: Levels | null
  onScenario?: (prices: Prices | null) => void
  compact?: boolean
  currency?: string
}) {
  const [inputs, setInputs] = useState<Inputs>(() => ({
    entry: initial ? String(initial.entry) : "",
    target: initial ? String(initial.target) : "",
    stop: initial ? String(initial.stop) : "",
    budget: "1000",
  }))
  const [result, setResult] = useState<Scenario | null>(null)
  const [problem, setProblem] = useState("")
  const [busy, setBusy] = useState(false)
  const { entry, target, stop, budget } = inputs
  useEffect(() => {
    if (!entry || !target || !stop || !budget) {
      setResult(null)
      setProblem("")
      setBusy(false)
      onScenario?.(null)
      return
    }
    const stopRequest = new AbortController()
    setBusy(true)
    setProblem("")
    const timer = window.setTimeout(() => {
      request<Scenario>("simulator", jsonRequest({ entry, target, stop, budget }, "POST", stopRequest.signal)).then(result => {
        if (stopRequest.signal.aborted) return
        const prices = { entry: Number(entry), target: Number(target), stop: Number(stop) }
        setResult(result)
        onScenario?.(prices)
      }).catch(error => {
        if (!stopRequest.signal.aborted) {
          setResult(null)
          setProblem(errorMessage(error))
          onScenario?.(null)
        }
      }).finally(() => { if (!stopRequest.signal.aborted) setBusy(false) })
    }, 120)
    return () => { window.clearTimeout(timer); stopRequest.abort() }
  }, [entry, target, stop, budget, onScenario])

  const reward = result ? Number(result.target_pnl) : 0
  const risk = result ? Math.abs(Number(result.stop_pnl)) : 0
  const max = Math.max(reward, risk)
  return <Card className={"simulator-card" + (compact ? " compact-simulator" : "")}>
    <div className="section-title"><Calculator size={17} /><h2>Trade simulator</h2><Help topic="methodology/trade-simulator" /></div>
    <p className="muted">Hypothetical long scenario · Whole shares</p>
    <div className="simulator-grid">
      <div className="simulator-fields">
        {([["entry", "Entry"], ["target", "Profit target"], ["stop", "Stop-loss"], ["budget", "Position budget"]] as const).map(([key, label]) =>
          <CurrencyInput key={key} label={label} symbol={currencySymbol(currency)} value={inputs[key]} onChange={value => setInputs(previous => ({ ...previous, [key]: value }))} />)}
      </div>
      <div className="simulator-result" aria-live="polite" aria-busy={busy}>
        <div className="pnl-metrics">
          <div><span>Potential profit</span><strong className="positive" data-testid="target-pnl">{result ? "+" + money(reward, currency) : "—"}</strong><small>{result ? "+" + fixed(Number(result.return_pct), 2) + "%" : "At target"}</small></div>
          <div><span>Potential loss</span><strong className="negative" data-testid="stop-pnl">{result ? "−" + money(risk, currency) : "—"}</strong><small>{result ? "−" + fixed(Number(result.risk_pct), 2) + "%" : "At stop"}</small></div>
        </div>
        <div className="reward-ratio"><span>Reward / risk <Help topic="glossary/reward-to-risk" /></span><strong data-testid="reward-risk">{result ? fixed(Number(result.reward_to_risk), 2) + ":1" : "—"}</strong></div>
        <div className="comparison-bar"><span>Reward</span><Progress className="reward-bar" aria-label="Reward" value={max ? reward / max * 100 : 0} /></div>
        <div className="comparison-bar"><span>Risk</span><Progress className="risk-bar" aria-label="Risk" value={max ? risk / max * 100 : 0} /></div>
        <div className="sizing">
          {result ? <><b>{int.format(result.shares)} whole shares</b><span>{money(result.capital_used, currency)} capital used</span><span>{money(result.risk_per_share, currency)} risk / share</span></> : <span>Enter prices and a budget to calculate a scenario.</span>}
        </div>
      </div>
    </div>
    {problem && <Notice error>{problem}</Notice>}
    {result?.shares === 0 && <Notice>The budget does not cover one share at the entered price.</Notice>}
  </Card>
}
