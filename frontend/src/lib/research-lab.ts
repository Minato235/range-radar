import { useEffect, useState } from "react"
import { errorMessage, request } from "@/lib/radar"
import type { Verification } from "@/lib/research"
import type { StrategyKey } from "@/lib/research-workspace"

export type Artifact = { id: string; label: string; type: string; bytes: number }
export type Status = "engineering" | "pilot" | "exploratory" | "inconclusive" | "rejected" | "blocked" | "restricted" | "readiness"
export type Phase = {
  id: string; title: string; date: string; status: Status; question: string; conclusion: string
  files: Artifact[]; configurations: string | null; summary_only: boolean
  strategy: string | null; period: string | null; annual_source: string | null
  dataset: string | null; method: string | null
}
export type Catalog = { phases: Phase[]; verification: (Verification & { scope?: string })[]; series: string[] }
export type Experiment = {
  schema_version: 1; experiment_id: string; title: string; strategy_version: string
  configuration: { strategy: StrategyKey; entry: string; stop_atr: number | null; target_buffer: string | null; planned_r: number | null; details: string }
  manifest: { id: string; source: string; sha256: string; coverage: string }
  period: { partition: "training" | "validation"; start: string; end: string }
  execution_assumptions: string[]; limitations: string[]; verification: "reported" | "reconciled" | "summary_only"; annual: Annual[]
  question: string | null; hypothesis: string | null; conclusion: string | null; next_step: string | null
}
export const annualMetrics = {
  stocks_scanned: "Stocks evaluated", eligible_stocks: "Qualifying stocks", signals: "Signals", executed: "Executed trades",
  wins: "Winning trades", losses: "Losing trades", breakeven: "Breakeven trades", unresolved: "Unresolved positions",
  scored: "Scored trades", win_rate: "Win rate", mean_r: "Mean realized R", expectancy_r: "Net expectancy in R",
  expectancy_cash: "Net expectancy per trade", profit_factor: "Profit factor", mean_holding_sessions: "Mean holding sessions", costs: "Transaction costs",
  midyear_open_positions: "Positions carried across a year boundary", exposure: "Exposure", max_drawdown: "Maximum drawdown",
  capital_utilization: "Capital utilization",
} as const
export type AnnualMetrics = Partial<Record<keyof typeof annualMetrics, number | null>>
export type Annual = AnnualMetrics & { year: number; basis: "entry_cohort" | "calendar_realized"; portfolio_model: string | null; opportunity_cost: string | null }
export type Publication = { experiments: Experiment[]; rejected_receipts: number }
export type Workspace = Catalog & Publication
export type Row = Record<string, string | null>
export type TableData = { columns: string[]; rows: Row[]; total: number; options: Record<string, string[]> }
export type Dividends = {
  symbol: string; ex_dividend_date: string; declaration_date: string | null; record_date: string | null
  payable_date: string | null; cash_rate_historical_basis: number | null; alpaca_rates: number[]; rule_or_issuer_source: string
}
export type Integrity = {
  available: boolean; passed: boolean; restricted: boolean; issues: string[]; symbols: string[]; coverage: Row[]
  warmup: string[]; dividends: Dividends[]; adjusted_bars_verified: number | null
}
export type TradeSeries = { trades: number; win_rate: number | null; returns: number[]; curve: { date: string; cumulative_r: number; drawdown_r: number }[] }

export const statusLabels: Record<Status, string> = {
  engineering: "Engineering verified", pilot: "Data feasibility", exploratory: "Exploratory", inconclusive: "Inconclusive",
  rejected: "Rejected", blocked: "Integrity gate failed", restricted: "Restricted research", readiness: "Readiness assessed",
}
export const artifactPath = (id: string) => id.split("/").map(encodeURIComponent).join("/")
export const artifactUrl = (id: string) => "/api/research-lab/file/" + artifactPath(id)

export function useLab<T>(key: string | null) {
  const [state, setState] = useState<{ key: string; data?: T; error?: string }>()
  useEffect(() => {
    if (key === null) return
    const controller = new AbortController()
    request<T>("research-lab" + key, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setState({ key, data })
    }).catch(error => { if (!controller.signal.aborted) setState({ key, error: errorMessage(error) }) })
    return () => controller.abort()
  }, [key])
  const current = state?.key === key ? state : undefined
  return { data: current?.data, error: current?.error, pending: key !== null && !current }
}

export function tableKey(id: string, filters: Record<string, string> = {}, page = 1, size = 25, search = "") {
  const params = new URLSearchParams({ page: String(page), size: String(size), search })
  for (const [key, value] of Object.entries(filters)) if (value) params.append("filters", `${key}:${value}`)
  return "/table/" + artifactPath(id) + "?" + params
}

export const number = (value: string | number | null | undefined) => {
  if (value == null || value === "") return null
  const numeric = Number(value)
  return Number.isFinite(numeric) ? numeric : null
}
