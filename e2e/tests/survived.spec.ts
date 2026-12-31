import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { LEFT_BEHIND, type LeftBehind } from './left-behind'
import { ADMIN, DATABASE, dialog, expect, fillSignIn, open, signInQuietly, test, WORKSPACE } from './support'

/** Runs after the container was made anew on the same volumes; first-start.spec.ts left things behind. */
const left = JSON.parse(readFileSync(join(process.env.E2E_SHARED ?? '/shared', LEFT_BEHIND), 'utf8')) as LeftBehind

test('people, accounts and pools are still there', async ({ page }) => {
  expect(await (await page.request.get('/api/setup')).json()).toEqual({ required: false })
  expect(await (await page.request.get('/api/health')).json()).toMatchObject({ status: 'ok', database: DATABASE })
  await page.goto('/')
  await fillSignIn(page, ADMIN)
  await expect(page).toHaveURL(/\/overview$/)
  const me = await signInQuietly(page, ADMIN)
  expect((await me.api.get<{ name: string }[]>('/workspaces')).map((w) => w.name)).toEqual([WORKSPACE])
  await open(page, me, 'accounts')
  await expect(page.getByTestId('account-item')).toContainText('留下的钥匙')
  await open(page, me, 'pools')
  await expect(page.getByRole('heading', { name: '留下的号池' })).toBeVisible()
})

test('a key sealed before still opens: the application asks through the gateway', async ({ request, standIns }) => {
  standIns.ai.key(left.apiKey, { models: ['gpt-e2e'], text: '还在' })
  const answer = await request.post('/v1/chat/completions', {
    headers: { authorization: `Bearer ${left.appKey}` },
    data: { model: 'gpt-e2e', messages: [{ role: 'user', content: '还在吗' }] },
  })
  expect(answer.status()).toBe(200)
  expect(JSON.stringify(await answer.json())).toContain('还在')
})

/** The last one: it signs everybody out, and the server starts again. */
test('a backup brings back what was there', async ({ page, admin }) => {
  test.setTimeout(150_000)
  const me = await signInQuietly(page, ADMIN)
  const pools = `/workspaces/${me.workspace}/pools`
  await open(page, me, 'settings/backups')
  if (DATABASE !== 'sqlite') {
    // PostgreSQL is restored with the command; the page says so and offers nothing else.
    await expect(page.getByRole('button', { name: '选择文件' })).toHaveCount(0)
    return
  }
  await page.getByRole('button', { name: '立即备份' }).click()
  const made = page.getByRole('listitem').filter({ hasText: '手动' })
  await expect(made).toHaveCount(1, { timeout: 30_000 })
  await admin.post(pools, { name: '备份以后的', use: 'gateway' })

  await made.getByRole('button').click()
  await page.getByRole('menuitem', { name: '恢复…' }).click()
  await expect(dialog(page)).toContainText('现在的数据会先挪到备份文件夹')
  await dialog(page).getByLabel('你在 ThingPrism 的密码').fill(ADMIN.password)
  await dialog(page).getByRole('button', { name: '恢复并重启' }).click()

  // Everybody signs in again; the page finds that out by itself.
  await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible({ timeout: 90_000 })
  const again = await signInQuietly(page, ADMIN)
  const names = (await again.api.get<{ name: string }[]>(pools)).map((p) => p.name)
  expect(names).toContain('留下的号池')
  expect(names).not.toContain('备份以后的')
  await open(page, again, 'settings/backups')
  await expect(page.getByText(/已经恢复到 .* 的备份/)).toBeVisible()
})
