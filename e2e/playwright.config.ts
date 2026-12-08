import { defineConfig, devices } from '@playwright/test'

/**
 * Browser end-to-end tests against a running ThingPrism container. Run them with `make e2e`,
 * which builds the image, starts personal (SQLite) and team (PostgreSQL) stacks and runs the
 * `@fresh` tests, recreates the container and runs the `@persisted` tests. See e2e/run.sh.
 */
export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  timeout: 30_000,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8736',
    locale: 'zh-CN',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
