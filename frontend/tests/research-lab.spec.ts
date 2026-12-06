import { expect, test } from "@playwright/test"

test("opens all Research Lab tabs and reports the saved archive gate and verification receipt", async ({ page }) => {
  await page.goto("/#/research-lab")
  await expect(page.getByRole("heading", { name: "Research Lab", exact: true })).toBeVisible()
  const nav = page.getByRole("navigation", { name: "Research Lab sections" })
  await expect(nav.getByRole("link")).toHaveText([
    "Research Overview", "Strategy Experiments", "Backtesting Results", "Data Integrity", "Multi-Timeframe Analysis", "Research History",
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
