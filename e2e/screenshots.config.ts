import { defineConfig, devices } from '@playwright/test'

/** The README screenshots (screenshots/readme.spec.ts). Run them with `make screenshots`. */
export default defineConfig({
  testDir: './screenshots',
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8736',
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    colorScheme: 'light',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 } }],
})
