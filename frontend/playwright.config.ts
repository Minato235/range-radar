import { defineConfig, devices } from "@playwright/test"

const url = "http://127.0.0.1:8015"
const executablePath = process.env.RANGE_RADAR_BROWSER

export default defineConfig({
  testDir: "./tests",
  timeout: 35_000,
  workers: 1,
  use: { baseURL: url, launchOptions: executablePath ? { executablePath } : undefined, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 950 } } },
    { name: "mobile", use: { ...devices["iPhone 13"], defaultBrowserType: "chromium", reducedMotion: "reduce" } },
  ],
  webServer: {
    command: ".venv/bin/python -B tests/browser_server.py",
    cwd: "..",
    url,
    timeout: 45_000,
  },
})
