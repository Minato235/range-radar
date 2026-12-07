import { expect, test } from "@playwright/test"

test("renders research overview, comparison and filtered metrics", async ({ page }) => {
  await page.goto("/#/backtesting")
  await expect(page.getByRole("heading", { name: "Research", exact: true })).toBeVisible()
  await expect(page.getByText("A reliable statistical trading edge has not been established.")).toBeVisible()
  await expect(page.getByRole("table", { name: "Reference performance" }).getByText("-$0.25")).toBeVisible()
  await page.getByRole("link", { name: "Strategy comparison", exact: true }).click()
  const comparison = page.getByRole("table", { name: "Strategies and execution" })
  await expect(comparison.getByText("Reversal confirmation")).toBeVisible()
  await expect(comparison.getByText("—", { exact: true }).first()).toBeVisible()
  await expect(comparison.getByRole("columnheader", { name: "Distinct entries" })).toBeVisible()
  await page.getByRole("link", { name: "Configuration matrix", exact: true }).click()
  await expect(page.getByText("2 saved configurations")).toBeVisible()
  await page.getByLabel("Execution policy").selectOption("limit")
  await expect(page.getByText("1 saved configurations")).toBeVisible()
  await expect(page.getByRole("table", { name: "Saved configurations" }).getByText("$0.50")).toBeVisible()
  await page.getByLabel("Holding cap").selectOption("21")
  await expect(page.getByText("No saved configuration matches")).toBeVisible()
})

test("searches saved executions and pre-entry rejection reasons", async ({ page }) => {
  await page.goto("/#/backtesting/trades")
  const results = page.getByRole("table", { name: "Historical trade records" })
  await expect(page.getByText("3 matching records")).toBeVisible()
  await page.getByLabel("Symbol", { exact: true }).fill("bmy")
  await page.getByLabel("Strategy", { exact: true }).selectOption("support_bounce")
  await page.getByLabel("Outcome", { exact: true }).selectOption("skipped")
  await page.getByLabel("Signal start date").fill("2020-01-01")
  await page.getByRole("button", { name: "Search records" }).click()
  await expect(page.getByText("1 matching records")).toBeVisible()
  await expect(results.getByText("open above entry cap")).toBeVisible()
  await page.getByRole("button", { name: "Reset", exact: true }).click()
  await page.getByLabel("Outcome", { exact: true }).selectOption("rejected")
  await page.getByLabel("Exit or rejection reason").selectOption("bullish_reversal_filter")
  await page.getByRole("button", { name: "Search records" }).click()
  await expect(results.getByText("bullish reversal filter")).toBeVisible()
  await page.getByRole("button", { name: "Reset", exact: true }).click()
  await page.getByLabel("Search records", { exact: true }).fill("above entry cap")
  await page.getByRole("button", { name: "Search records" }).click()
  await expect(page.getByText("1 matching records")).toBeVisible()
  await page.getByLabel("Sort trades by", { exact: true }).selectOption("symbol:asc")
  await expect(results.getByText("open above entry cap")).toBeVisible()
})

test("switches saved Plotly examples, enters full screen and stays within viewport", async ({ page, isMobile }) => {
  await page.goto("/#/backtesting/visual/6")
  await expect(page.getByRole("heading", { name: "BMY", exact: true })).toBeVisible()
  await expect(page.locator(".js-plotly-plot .candlesticklayer, .js-plotly-plot .boxlayer").first()).toBeVisible()
  await page.getByLabel("Reviewed trade").selectOption("20")
  await expect(page.getByRole("heading", { name: "SLB", exact: true })).toBeVisible()
  await expect(page.getByText("The tinted right side", { exact: false })).toBeVisible()
  if (isMobile) {
    await page.getByRole("button", { name: "Chart legend", exact: true }).click()
    await expect(page.getByText("Daily OHLC", { exact: true })).toBeVisible()
  }
  await page.getByRole("button", { name: "Full screen chart", exact: true }).click()
  await expect(page.getByRole("button", { name: "Exit full screen chart" })).toBeVisible()
  await page.getByRole("button", { name: "Exit full screen chart" }).click()
  const dimensions = await page.evaluate(() => ({ document: document.documentElement.scrollWidth, viewport: window.innerWidth }))
  expect(dimensions.document).toBeLessThanOrEqual(dimensions.viewport + 1)
})

test("shows reliability limits, evidence and an empty research bundle", async ({ page }) => {
  await page.goto("/#/backtesting/risk")
  await expect(page.getByRole("heading", { name: "Risk and reliability" })).toBeVisible()
  await expect(page.getByText("95% date-block interval", { exact: false })).toBeVisible()
  await page.getByRole("link", { name: "Journal", exact: true }).click()
  await page.getByRole("link", { name: "Saved reports", exact: true }).click()
  await expect(page.getByText("Synthetic fixture", { exact: true })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Saved synthetic report" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Reproduce the studies" })).toHaveAttribute("href", /learn\/research\/research-dashboard/)
  await page.route("**/api/research", route => route.fulfill({ json: {
    available: false, message: "Publish your local research artifacts to open these results.", tables: [],
    reports: [], sample_count: 0, training: { start: "2016-01-01", end: "2020-12-31" },
  } }))
  await page.goto("/#/backtesting/overview")
  await page.reload()
  await expect(page.getByText("Local research artifacts unavailable")).toBeVisible()
  await expect(page.getByRole("link", { name: "Reproduction instructions" })).toBeVisible()
})

test("report tables show a summary, sort, color signs and chart a column", async ({ page }) => {
  const markdown = [
    "# Charted report", "",
    "| Formation | Cap | Closed | Realized R | Net/trade $ | Costs $ |",
    "|---:|---:|---:|---:|---:|---:|",
    "| 40 | 3 | 29 | -0.33 | -0.22 | 1.59 |",
    "| 60 | 5 | 33 | 0.31 | 0.65 | 2.09 |",
    "| 60 | 21 | 30 | 0.52 | 0.87 | 1.69 |",
  ].join("\n")
  await page.route("**/api/research/reports/**", route => route.fulfill({ json: { title: "Charted report", markdown } }))
  await page.goto("/#/backtesting/journal")
  const summary = page.getByLabel("Report summary")
  await expect(summary.getByText("Setups tested")).toBeVisible()
  await expect(summary.getByText("0.52R")).toBeVisible()
  await expect(summary.getByText("60 · 21", { exact: true })).toBeVisible()
  await expect(summary.getByText("1 / 3", { exact: true })).toBeVisible()
  const table = page.getByRole("region", { name: "Report table" })
  await expect(table.getByRole("cell", { name: "-0.33", exact: true })).toHaveClass(/negative/)
  await expect(table.getByRole("cell", { name: "1.59", exact: true })).not.toHaveClass(/positive|negative/)
  await table.getByRole("button", { name: "Realized R" }).click()
  await expect(table.getByRole("columnheader", { name: "Realized R" })).toHaveAttribute("aria-sort", "descending")
  await expect(table.locator("tbody tr").first().locator("td").nth(3)).toHaveText("0.52")
  await page.getByRole("button", { name: "Show chart" }).click()
  await expect(page.getByLabel("Chart column")).toHaveValue("3")
  const chart = page.getByRole("img", { name: "Bar chart of Realized R by setup" })
  await expect(chart.locator(".barlayer")).toBeVisible({ timeout: 15_000 })
  await page.getByLabel("Chart column").selectOption({ label: "Net/trade $" })
  await expect(page.getByRole("img", { name: "Bar chart of Net/trade $ by setup" })).toBeVisible()
})
