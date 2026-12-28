import { defineConfig, devices } from '@playwright/test'

/**
 * Browser end-to-end tests against a running ThingPrism container. Run them with `make e2e`, which
 * starts personal (SQLite) and team (PostgreSQL) stacks from the built image. See e2e/run.sh.
 *
 *   first-start  sets up the empty server; everything else depends on it
 *   desktop      every test in tests/, each in a workspace of its own
 *   phone        tests/phone/, in the layout for phones
 *   survived     tests/survived.spec.ts, after the container was recreated on the same volumes
 */
const desktop = { ...devices['Desktop Chrome'], viewport: { width: 1360, height: 850 } }

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env.CI,
  reporter: [['list']],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8736',
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    trace: 'retain-on-failure',
    actionTimeout: 10_000,
  },
  projects: [
    { name: 'first-start', testMatch: 'first-start.spec.ts', use: desktop },
    { name: 'desktop', testIgnore: ['first-start.spec.ts', 'survived.spec.ts', 'phone/**'], dependencies: ['first-start'], use: desktop },
    { name: 'phone', testMatch: 'phone/**', dependencies: ['first-start'], use: devices['Pixel 7'] },
    { name: 'survived', testMatch: 'survived.spec.ts', use: desktop },
  ],
})
