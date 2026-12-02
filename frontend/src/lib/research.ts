import type { Figure } from "@/lib/radar"

export const studies = { original: "Original ten stocks", expanded: "Expanded universe", india: "India · Nifty 50 (2015)" }
// The India study reports one-share results in rupees. The US studies use dollars.
export const studyCurrency = (study?: string | null) => study === "india" ? "INR" : "USD"
export const strategies = {
  support_bounce: "Support bounce", direct_breakout: "Direct breakout", breakout_retest: "Breakout retest", reversal: "Reversal confirmation",
  trend_filter: "Bounce · market uptrend", recency_filter: "Bounce · recent resistance", trend_recency_filter: "Bounce · both filters",
}
export const executionPolicies = {
  opening: "Opening-only", limit: "Resting limit", exclude_intraday: "Limit · exclude intraday", adverse_stop_price: "Limit · adverse stop",
}
export const costs = { baseline: "5 bps slippage", higher: "10 bps slippage", high: "20 bps + 5 bps commission", exclude_intraday: "5 bps · exclude intraday", india_fees: "5 bps + 11 bps Indian fees" }
export const outcomes = { win: "Win", loss: "Loss", flat: "Breakeven", skipped: "Skipped", rejected: "Rejected", open: "Open", unresolved: "Unresolved" }
export const formations = [40, 60]
export const caps = [3, 5, 7, 10, 15, 21]
export const label = (choices: Record<string, string>, value: string | null) => value ? choices[value] ?? value.replaceAll("_", " ") : "—"

export type Configuration = {
  study: string; strategy: string; execution: string; cost: string; formation: number; cap: number
  signals: number | null; fills: number | null; skips: number | null; scored_trades: number | null; unresolved_trades: number | null
  net_expectancy: number | null; average_realized_r: number | null; profit_factor: number | null; win_rate: number | null
  average_winner: number | null; average_loser: number | null; average_holding_sessions: number | null
  transaction_costs: number | null; intraday_fills: number | null; expectancy_low: number | null; expectancy_high: number | null
  mean_r_low: number | null; mean_r_high: number | null; positive_stocks: number | null; stocks_with_scored_trades: number | null
  skipped_by_reason: Record<string, number>; exits_by_reason: Record<string, number>
}
export type Distinct = Pick<Configuration, "study" | "strategy" | "execution" | "cost"> & { distinct: number | null; repeated: number | null }
export type Summary = {
  available: boolean; message?: string
  training: { start: string; end: string }
  coverage?: { frozen: number; usable: number; unavailable: number } | null
  trade_count?: number
  tables: string[]; reasons?: string[]; sample_count: number
  reports: { id: string; title: string }[]
  milestones?: { id: string; title: string; section: string; document?: string; report?: boolean }[]
}
export type StudyTrade = {
  id: number; symbol: string; study: string; strategy: string; outcome: string; reason: string | null
  signal: string; entry_date: string | null; scheduled?: string | null; exit_date: string | null
  formation: number; cap: number | null; execution: string | null; cost: string | null; timing?: string | null
  entry: number | null; entry_low: number | null; entry_high: number | null; target: number | null; stop: number | null
  invalidation?: number | null
  exit: number | null; net_pnl: number | null; realized_r: number | null; detail?: string | null
  ambiguities?: string[]; quality?: number | null
}
export type Sample = {
  case: number; symbol: string; outcome: string; cohort: string; signal: string; entry: string; exit: string
  range_quality: number | null; support_touches: number | null; resistance_touches: number | null
  net_pnl: number | null; realized_r: number | null
}
export type Paired = {
  formation: number; cap: number; expectancy_difference: number | null; expectancy_low: number | null; expectancy_high: number | null
  mean_r_difference: number | null; mean_r_low: number | null; mean_r_high: number | null
}
export type Concentration = {
  formation: number; cap: number; execution: string; exclude_top: number; excluded: string
  scored_trades: number | null; net_expectancy: number | null; average_realized_r: number | null
}
export type Coverage = {
  symbol: string; sector: string; cohort: string; coverage_status: string; available_training: number; expected_training: number
  archived_removal: string; download: string; request_end_exclusive: string; reason: string
}
export type Verification = { suite: string; passed: number; skipped: number; failed: number; verified_at: string; evidence: string }
export type FigureResult = { symbol: string; signal: string; figure: Figure }
export type TradePage = { total: number; page: number; size: number; rows: StudyTrade[] }
