import { useEffect, useState } from "react"
import { errorMessage, request } from "@/lib/radar"
import type { Verification } from "@/lib/research"

export type Artifact = { id: string; label: string; type: string; bytes: number }
export type Status = "engineering" | "pilot" | "exploratory" | "inconclusive" | "rejected" | "blocked" | "restricted" | "readiness"
export type Phase = {
  id: string; title: string; date: string; status: Status; question: string; conclusion: string
  files: Artifact[]; configurations: string | null; summary_only: boolean
}
export type Catalog = { phases: Phase[]; verification: (Verification & { scope?: string })[]; series: string[] }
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
