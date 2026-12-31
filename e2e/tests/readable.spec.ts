import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'

import { addKeyAccount, newApp, newKey } from './keys'
import { ADMIN, DATABASE, expect, open, signInQuietly, test } from './support'

/** axe-core looks at every page as a screen reader and somebody with weak eyes would. */
const axe = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8')
const PAGES = ['overview', 'accounts', 'pools', 'proxies', 'work', 'chat', 'usage', 'gateway', 'gateway?tab=models', 'gateway?tab=requests', 'toolkit', 'notifications', 'settings/general', 'settings/appearance', 'settings/notifications', 'settings/board', 'settings/privacy', 'settings/security', 'settings/devices', 'settings/team', 'settings/team?tab=groups', 'settings/team?tab=roles', 'settings/logs', 'settings/about']
const RULES = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']

interface Finding {
  id: string
  impact: string
  nodes: { html: string }[]
}

// The pages are the same with either database: once is enough.
test.skip(DATABASE !== 'sqlite', 'looked at with SQLite')

for (const [locale, colorScheme] of [
  ['zh-CN', 'light'],
  ['en-US', 'dark'],
] as const) {
  test.describe(`${locale}, ${colorScheme}`, () => {
    test.use({ locale, colorScheme })

    test('every page can be read, by eye and by a screen reader, and loads without a fault', async ({ page, owner, standIns }) => {
      test.setTimeout(180_000)
      const ws = `/workspaces/${owner.workspace}`
      const account = await addKeyAccount(owner, '主力', newKey(standIns.ai, { models: ['gpt-e2e'] }))
      await owner.api.post(`${ws}/pools`, { name: '网关池', use: 'gateway', account_ids: [account.id] })
      await owner.api.post(`${ws}/proxies`, { name: '洛杉矶一号', address: 'http://127.0.0.1:9' })
      await owner.api.post(`${ws}/team/groups`, { name: '研发', member_ids: [] })
      await newApp(owner, '周报脚本')
      const found: string[] = []
      let path = ''
      page.on('pageerror', (error) => found.push(`${path}: ${error.message}`))
      page.on('response', (answer) => answer.status() >= 400 && found.push(`${path}: ${answer.status()} ${new URL(answer.url()).pathname}`))
      for (path of PAGES) {
        await open(page, owner, path)
        await expect(page.getByRole('heading', { level: 1 }).first()).toBeAttached()
        await page.waitForTimeout(400) // what is loaded, and what fades in
        await page.evaluate(axe)
        const serious = await page.evaluate(async (values) => {
          const { violations } = await (globalThis as unknown as { axe: { run: (what: Document, how: object) => Promise<{ violations: Finding[] }> } }).axe.run(document, { resultTypes: ['violations'], runOnly: { type: 'tag', values }, rules: { 'heading-order': { enabled: true } } })
          return violations.filter((v) => v.impact === 'serious' || v.impact === 'critical' || v.id === 'heading-order').map((v) => `${v.id}: ${v.nodes[0]!.html.slice(0, 160)}`)
        }, RULES)
        found.push(...serious.map((one) => `${path}: ${one}`))
      }
      expect(found).toEqual([])
    })
  })
}

test('in a low window the settings stay in sight, and a page further down is scrolled to', async ({ page, owner }) => {
  await page.setViewportSize({ width: 1000, height: 460 })
  await open(page, owner, 'toolkit')
  const rail = page.getByRole('navigation', { name: '主导航' })
  await expect(rail.getByRole('link', { name: '设置' })).toBeInViewport({ ratio: 1 })
  await expect(rail.getByRole('link', { name: '技能·MCP' })).toBeInViewport({ ratio: 0.9 })
})

test('a server in a container is not asked for whom it works', async ({ page }) => {
  const admin = await signInQuietly(page, ADMIN)
  const failed: string[] = []
  page.on('response', (answer) => answer.status() >= 400 && failed.push(`${answer.status()} ${new URL(answer.url()).pathname}`))
  await open(page, admin, 'settings/devices')
  await expect(page.getByTestId('device-item').first()).toBeVisible()
  await page.waitForTimeout(500)
  expect(failed).toEqual([])
})
