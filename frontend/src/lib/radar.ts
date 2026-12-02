import { useEffect, useState } from "react"

export type Status = "Watch" | "Wait" | "Reject"
export type Coverage = "Complete" | "Incomplete" | "Stale" | "Missing"
export type Member = { symbol: string; name: string }
export type Rules = Record<string, number>
export type Layers = Record<"patterns" | "zones" | "trendlines" | "pivots" | "trade_levels" | "detailed", boolean>
export type Field = { key: string; label: string; min: number; max: number | null; step: number; topic: string }
export type MarketKey = "us" | "in"
export type Market = { key: MarketKey; label: string; index_name: string; currency: string; timezone: string }
export type Source = {
  provider: string; latest_session: string | null; downloaded_at: number | null; source: string; freshness: string
  market?: MarketKey; timezone?: string
}
export type Review = { state: string; summary: string; confirmation: string }
export type Row = Member & {
  rank: number | null; status: Status; reason: string; quality: number | null; width: number | null
  volume: number | null; position: number | null; support_touches: number | null; resistance_touches: number | null
  close: number | null; coverage: Coverage; coverage_detail: string; review: Review | null
}
export type Snapshot = {
  id: string; session: string; finished_at: number; note: string | null; rules: Rules
  counts: Partial<Record<Status, number>>; coverage: Partial<Record<Coverage, number>>; rows: Row[]
}
export type Job = { id: string; state: "running" | "failed" | "complete"; done: number; total: number; message: string }
export type Bootstrap = {
  market: Market; markets: Market[]
  snapshot: Snapshot | null; source: Source; symbols: Member[]; watchlist: Member[]; job: Job | null
  defaults: { scan: Rules; setup: Rules; layers: Layers }; fields: { scan: Field[]; setup: Field[] }
}
type Zone = { low: number; high: number; center: number; touches: number[] }
export type Metrics = {
  support: Zone; resistance: Zone; quality: number; raw_quality: number; width_pct: number; position_pct: number
  containment_pct: number; alternations: number; trend_ratio: number
  score_breakdown: { containment: number; alternations: number; balanced_touches: number; trend: number }
}
export type Levels = { entry: number; entry_low: number; entry_high: number; target: number; stop: number; invalidation: number }
export type Setup = {
  pattern: string; status: Status; reason: string; confirmation: string; invalidation: string
  metrics: Metrics | null; review: Review | null; levels: Levels | null
}
export type Shape = { name?: string; y0?: number; y1?: number; [key: string]: unknown }
export type Figure = {
  data: Record<string, unknown>[]
  layout: Record<string, unknown> & { shapes?: Shape[] }
}
export type Prices = { entry: number; target: number; stop: number }
export type Analysis = {
  row: Row; scanner_metrics: Metrics | null; source: Source; sessions: string[]; as_of: string | null
  setup: Setup | null; figure: Figure | null; trade_colors?: Record<keyof Prices, string>
}
export type Scenario = { shares: number; capital_used: string; return_pct: string; risk_pct: string; risk_per_share: string; reward_to_risk: string; target_pnl: string; stop_pnl: string }
export type Docs = Record<string, { title: string; markdown: string; sections: Record<string, { title: string; definition: string }> }>

export const STATUSES: Status[] = ["Watch", "Wait", "Reject"]
export const themeChoices = ["System", "Light", "Dark"] as const
export type Theme = typeof themeChoices[number]
export const int = new Intl.NumberFormat("en-US")
const currencies: Record<string, Intl.NumberFormat> = {
  USD: new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }),
  INR: new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }),
}
export const money = (value: number | string | null, currency = "USD") =>
  value === null ? "—" : (currencies[currency] ?? currencies.USD).format(Number(value))
// Yahoo NSE symbols end in .NS. Everything else is a US listing.
export const marketOf = (symbol: string): MarketKey => symbol.endsWith(".NS") ? "in" : "us"
export const currencyOf = (symbol: string) => marketOf(symbol) === "in" ? "INR" : "USD"
export const currencySymbol = (currency: string) => currency === "INR" ? "₹" : "$"
export const fixed = (value: number | null, digits = 1) => value === null ? "—" : value.toFixed(digits)
export const percent = (value: number | null) => value === null ? "—" : fixed(value) + "%"
export const volume = (value: number | null) => value === null ? "—" : fixed(value / 1e6, 2) + "M"
const clock = (timeZone: string) => new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZone, timeZoneName: "short" })
const clocks: Record<string, Intl.DateTimeFormat> = {}
export const downloaded = (value: number | null, timeZone = "America/New_York") =>
  value === null ? "None recorded" : (clocks[timeZone] ??= clock(timeZone)).format(value * 1000)

export async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + url, options)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = body.detail
    const message = Array.isArray(detail)
      ? detail.map((item: { loc: string[]; msg: string }) => item.loc.slice(1).join(" · ") + " " + item.msg).join(". ")
      : detail
    throw new Error(message || "Request failed (" + response.status + ").")
  }
  return response.json()
}

export function jsonRequest(body: unknown, method = "POST", signal?: AbortSignal): RequestInit {
  return { method, signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "An unexpected error occurred."
}

export function usePreference<T>(key: string, fallback: T) {
  const storageKey = "range-radar:" + key
  const [value, setValue] = useState<T>(() => {
    try { return JSON.parse(localStorage.getItem(storageKey) ?? "null") ?? fallback } catch { return fallback }
  })
  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(value, (_, item) => typeof item === "number" && !Number.isFinite(item) ? undefined : item))
    } catch { /* The current tab still works. */ }
  }, [value, storageKey])
  return [value, setValue] as const
}

export function routeTo(page: string, ...segments: string[]) {
  return "#/" + [page, ...segments.map(encodeURIComponent)].join("/")
}

export function useRoute() {
  const read = () => window.location.hash.slice(2)
  const [hash, setHash] = useState(read)
  useEffect(() => {
    const update = () => setHash(read())
    window.addEventListener("hashchange", update)
    return () => window.removeEventListener("hashchange", update)
  }, [])
  return hash.split("/").map(value => {
    try { return decodeURIComponent(value) } catch { return "" }
  })
}
