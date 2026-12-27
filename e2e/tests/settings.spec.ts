import { type Page } from '@playwright/test'

import { ADMIN, DATABASE, expect, open, signInQuietly, test } from './support'

const theme = (page: Page) => page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)

test('the language changes at once, everywhere, and belongs to the person', async ({ page, owner, browser }) => {
  await open(page, owner, 'settings/general')
  const saved = page.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().endsWith('/api/auth/me'))
  await page.getByRole('radio', { name: 'English' }).click()
  await expect(page.getByRole('heading', { name: 'General', level: 1 })).toBeVisible()
  expect((await saved).ok()).toBe(true)
  const pages = {
    overview: 'Overview',
    accounts: /^Accounts/,
    pools: /^Pools/,
    proxies: /^Proxies/,
    work: 'Work',
    usage: 'Usage',
    gateway: 'Gateway',
    toolkit: 'Skills and MCP',
    'settings/devices': /^Computers/,
    'settings/team': 'Team',
    'settings/logs': 'Logs',
    'settings/about': 'About',
  }
  for (const [path, title] of Object.entries(pages)) {
    await open(page, owner, path)
    await expect(page.getByRole('heading', { name: title, level: 1 }).last()).toBeVisible()
    // The name of the workspace was chosen by its owner, in Chinese.
    const text = (await page.locator('main').innerText()).replaceAll('E2E 用户 的工作区', '').replaceAll('E2E 用户', '').replaceAll('简体中文', '')
    expect(text, path).not.toMatch(/[\u4e00-\u9fff]/)
  }

  await test.step('also in another browser, whose own language is Chinese', async () => {
    const { cookies } = await page.context().storageState()
    const context = await browser.newContext({ locale: 'zh-CN', storageState: { cookies, origins: [] } })
    const other = await context.newPage()
    await open(other, owner, 'accounts')
    await expect(other.getByRole('heading', { name: /^Accounts/, level: 1 })).toBeVisible()
    await context.close()
  })
})

test('the appearance changes at once and stays on this device', async ({ page, owner }) => {
  await open(page, owner, 'settings/appearance')
  await page.getByRole('radio', { name: '深色' }).click()
  await expect.poll(() => theme(page)).toContain('dark')
  await page.getByRole('radio', { name: '海蓝' }).click()
  await page.reload()
  await expect(page.getByRole('radio', { name: '海蓝' })).toBeChecked()
  expect(await theme(page)).toContain('dark')
})

test('a new version is found, shown with its notes, and never installed by itself', async ({ page, admin, standIns }) => {
  standIns.releases = [
    {
      tag_name: 'v99.0.0',
      name: 'ThingPrism 99.0.0',
      body: '<!-- lang:zh-CN -->\n## 亮点\n\n- 只在测试里出现的一条\n<!-- lang:en -->\n## Highlights\n\n- Only in tests\n',
      html_url: 'https://github.com/mqttsnet/thingprism/releases/tag/v99.0.0',
      published_at: '2026-12-01T00:00:00Z',
      prerelease: false,
      draft: false,
      assets: [],
    },
  ]
  const me = await signInQuietly(page, ADMIN)
  await open(page, me, 'settings/about')
  await page.getByRole('button', { name: '检查更新' }).click()
  await expect(page.getByText('99.0.0').first()).toBeVisible()
  await expect(page.getByText('只在测试里出现的一条')).toBeVisible()
  await expect(page.getByText('Only in tests')).toHaveCount(0)
  const health = await admin.get<{ status: string; database: string; version: string }>('/health')
  expect(health).toMatchObject({ status: 'ok', database: DATABASE })
  expect(health.version).not.toBe('99.0.0')
})
