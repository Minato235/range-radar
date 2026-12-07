import { routeTo } from "@/lib/radar"

export const strategyPlans = {
  range_bounce: {
    title: "Range Support Bounce",
    question: "Can a bounce near recurring support survive costs while leaving room to resistance?",
    pattern: "Stable zones with independently spaced support and resistance touches.",
    reward: "Prefer 2R. Require at least 1.5R net.",
    conclusion: "Earlier fixed-horizon variants did not establish a reliable edge. The dynamic protocol awaits approval.",
  },
  low_52_day: {
    title: "52-Day Low Recovery",
    question: "Can recovery near the prior 52-session low identify a repeatable entry?",
    pattern: "Repeated support near the prior 52-session low with a lower-low veto.",
    reward: "Compare 2R, 3R and 4R targets where resistance allows.",
    conclusion: "The draft defines a testable rule. No approved scored result is recorded for the planned comparison.",
  },
  low_52_week: {
    title: "52-Week Low Recovery",
    question: "Can recovery from a longer-term low identify a repeatable entry after a full warm-up?",
    pattern: "Repeated support near the prior 252-session low with a lower-low veto.",
    reward: "Compare 2R, 3R, 4R and 5R targets where resistance allows.",
    conclusion: "The 252-session warm-up and dated universe remain prerequisites for the planned comparison.",
  },
} as const
export type StrategyKey = keyof typeof strategyPlans
export const strategyLabels: Record<string, string> = {
  ...Object.fromEntries(Object.entries(strategyPlans).map(([id, value]) => [id, value.title])),
  data: "Historical data and multi-timeframe feasibility",
  direct_breakout: "Direct Breakout",
  breakout_retest: "Breakout Retest",
}
export const yearOptions: [string, string][] = Array.from({ length: 10 }, (_, index) => {
  const year = String(2016 + index)
  return [year, index >= 7 ? year + " · Phase 4 locked" : year]
})

export const workspaceTo = (tab = "overview", ...args: string[]) => routeTo("research", tab, ...args)

const labAliases: Record<string, [string, ...string[]]> = {
  overview: ["overview"], selection: ["data", "selection"], comparison: ["experiments", "comparison"],
  annual: ["results", "published-annual"], "trade-review": ["results", "published-trades"],
  integrity: ["data", "integrity"], experiments: ["experiments", "archive"], backtesting: ["results", "diagnostics"],
  timeframes: ["data", "timeframes"], history: ["journal", "timeline"],
}
const backtestAliases: Record<string, [string, ...string[]]> = {
  overview: ["results", "reference"], strategies: ["results", "comparison"], configurations: ["results", "configurations"],
  trades: ["results", "trades"], visual: ["results", "visual"], risk: ["results", "risk"],
  journal: ["journal", "reports"], annual: ["results", "published-annual"],
}

export function researchLocation(route: string, first?: string, second?: string, third?: string) {
  if (route === "research") return { tab: first ?? "overview", view: second, focus: third }
  if (route === "research-lab" || route === "backtesting") {
    const aliases = route === "research-lab" ? labAliases : backtestAliases
    const [tab, view] = Object.hasOwn(aliases, first ?? "overview") ? aliases[first ?? "overview"] : aliases.overview
    return { tab, view, focus: second }
  }
}

export function labLink(section: string, ...args: string[]) {
  return workspaceTo(...(labAliases[section] ?? labAliases.overview), ...args)
}

export function historicalLink(section: string, ...args: string[]) {
  return workspaceTo(...(backtestAliases[section] ?? backtestAliases.overview), ...args)
}
