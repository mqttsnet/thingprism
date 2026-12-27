import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { LEFT_BEHIND, type LeftBehind } from './left-behind'
import { ADMIN, DATABASE, expect, fillSignIn, open, signInQuietly, test, WORKSPACE } from './support'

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
  await expect(page.getByTestId('account-row')).toContainText('留下的钥匙')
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
