import { expect, test } from "@playwright/test"

test("opens all Research Lab tabs and reports the saved archive gate and verification receipt", async ({ page }) => {
  await page.goto("/#/research-lab")
  await expect(page.getByRole("heading", { name: "Research Lab", exact: true })).toBeVisible()
  const nav = page.getByRole("navigation", { name: "Research Lab sections" })
  await expect(nav.getByRole("link")).toHaveText([
    "Research Overview", "Stock Selection", "Strategy Comparison", "Annual Results", "Trade Visual Review", "Data Integrity",
    "Strategy Experiments", "Backtesting Results", "Multi-Timeframe Analysis", "Research History",
  ])
  await expect(page.getByText("1,791", { exact: true })).toBeVisible()
  await expect(page.getByText("Stage 1 integrity gate failed", { exact: true })).toBeVisible()
  await expect(page.getByRole("table", { name: "Verification results" }).getByText("42", { exact: true })).toBeVisible()

  await nav.getByRole("link", { name: "Data Integrity" }).click()
  await page.getByRole("button", { name: "TEST 2021 99.0000%" }).click()
  await expect(page.getByText("891 of 900 scheduled minutes · 9 unexplained · 0 empty sessions")).toBeVisible()
  await page.getByRole("button", { name: "Recorded gate failures" }).click()
  await expect(page.getByText("Synthetic missing minute.")).toBeVisible()

  await nav.getByRole("link", { name: "Multi-Timeframe Analysis" }).click()
  await expect(page.getByText("24", { exact: true }).first()).toBeVisible()
  await page.getByLabel("Required prior sessions").selectOption("40")
  await expect(page.getByText("23", { exact: true }).first()).toBeVisible()
  await expect(page.getByText("An accepted entry stays in its ledger", { exact: false })).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})

test("publishes approved selection, annual and trade evidence while keeping the holdout locked", async ({ page }) => {
  await page.goto("/#/research-lab/selection")
  await expect(page.getByRole("table", { name: "Selection decisions", exact: true }).getByText("Fixture accepted")).toBeVisible()
  await page.getByLabel("Eligibility status").selectOption("rejected")
  await expect(page.getByRole("table", { name: "Selection decisions", exact: true }).getByText("Volume at gate")).toBeVisible()
  await expect(page.getByText("Fixture accepted")).toHaveCount(0)
  await page.getByRole("link", { name: "Trade Visual Review", exact: true }).click()
  await page.getByRole("button", { name: "Review DEMO.A 2016-12-29" }).click()
  await expect(page.getByRole("heading", { name: "DEMO.A trade review" })).toBeVisible()
  await expect(page.locator('[aria-label="DEMO.A historical trade chart"] .candlesticklayer, [aria-label="DEMO.A historical trade chart"] .boxlayer')).toBeVisible()
  await expect(page.getByText("2017-01-03 · $12.00")).toBeVisible()

  await page.goto("/#/backtesting/annual")
  const results = page.getByRole("table", { name: "Annual results by accounting basis" })
  await expect(results.getByRole("row", { name: "Winning trades 1 0" })).toBeVisible()
  await expect(results.getByRole("row", { name: "Maximum drawdown Unavailable Unavailable" })).toBeVisible()
  await page.getByLabel("Research year").selectOption("2017")
  await expect(results.getByRole("row", { name: "Winning trades Unavailable 1" })).toBeVisible()
  await page.getByLabel("Research year").selectOption("2023")
  await expect(page.getByText("2023 final holdout is locked.")).toBeVisible()
  await expect(results).toHaveCount(0)

  await page.goto("/#/research-lab/history/3.5B")
  await expect(page.getByText("Summary-only evidence.")).toBeVisible()
})

test("filters archived experiments and opens original reports and modeled-performance charts", async ({ page }) => {
  await page.goto("/#/research-lab/experiments/3.4A.2")
  await expect(page.getByRole("heading", { name: "Range integrity experiments", exact: true })).toBeVisible()
  await page.getByLabel("Research report").selectOption("range-integrity-report.md")
  await expect(page.getByRole("heading", { name: "Saved study report" })).toBeVisible()
  await page.getByLabel("Formation", { exact: true }).selectOption("60")
  await expect(page.getByText("2 matching rows")).toBeVisible()
  const table = page.getByRole("table", { name: "Range integrity configurations" })
  await expect(table.getByText("—", { exact: true })).toBeVisible()
  await expect(table.getByText("50.0%", { exact: true })).toBeVisible()

  await page.getByRole("link", { name: "Backtesting Results" }).click()
  await expect(page.getByText("3 scored trades")).toBeVisible()
  await expect(page.locator('[aria-label="Cumulative realized R chart"] .scatterlayer')).toBeVisible()
  await page.getByLabel("Chart", { exact: true }).selectOption("drawdown_r")
  await expect(page.locator('[aria-label="Drawdown in R chart"] .scatterlayer')).toBeVisible()
  await page.getByLabel("Chart", { exact: true }).selectOption("returns")
  await expect(page.locator('[aria-label="Realized R distribution chart"] .barlayer')).toBeVisible()

  await page.getByRole("link", { name: "Research History" }).click()
  await page.getByRole("link", { name: "3.2B Historical data pilot" }).click()
  await expect(page.getByRole("heading", { name: "Historical data pilot", exact: true })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Gate for a full historical dataset" })).toBeVisible()
})
