import { writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { addKeyAccount, newApp, newKey } from './keys'
import { LEFT_BEHIND, type LeftBehind } from './left-behind'
import { ADMIN, expect, signInQuietly, test, WORKSPACE } from './support'

test('an empty server asks for its token and makes the first user its super admin', async ({ page, standIns }) => {
  const token = process.env.E2E_SETUP_TOKEN ?? ''
  expect(token, 'E2E_SETUP_TOKEN must be set').not.toBe('')
  const { required } = (await (await page.request.get('/api/setup')).json()) as { required: boolean }
  test.skip(!required, 'this server is set up already')

  await page.goto('/')
  await expect(page).toHaveURL(/\/setup$/)

  await test.step('a wrong token is refused', async () => {
    await page.locator('input[name=setup_token]').fill('not-the-token')
    await page.locator('input[name=email]').fill(ADMIN.email)
    await page.locator('input[name=display_name]').fill(ADMIN.name)
    await page.locator('input[name=password]').fill(ADMIN.password)
    await page.locator('input[name=workspace_name]').fill(WORKSPACE)
    await page.locator('button[type=submit]').click()
    await expect(page.getByText('初始化令牌不正确')).toBeVisible()
  })

  await test.step('one that comes with the address, as in the desktop app, leaves it at once', async () => {
    await page.goto('about:blank')
    await page.goto('/setup#setup_token=synthetic-token')
    await expect(page.locator('input[name=email]')).toBeVisible()
    await expect(page.locator('input[name=setup_token]')).toHaveCount(0)
    expect(page.url()).not.toContain('token')
    await page.goto('about:blank')
    await page.goto('/setup')
  })

  await test.step('the right one creates the workspace and signs in', async () => {
    await page.locator('input[name=email]').fill(ADMIN.email)
    await page.locator('input[name=display_name]').fill(ADMIN.name)
    await page.locator('input[name=password]').fill(ADMIN.password)
    await page.locator('input[name=workspace_name]').fill(WORKSPACE)
    await page.locator('input[name=setup_token]').fill(token)
    await page.locator('button[type=submit]').click()
    await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}\/overview$/)
    await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible()
    expect(((await (await page.request.get('/api/workspaces')).json()) as { name: string }[]).map((w) => w.name)).toEqual([WORKSPACE])
  })

  await test.step('it cannot be done twice', async () => {
    expect(await (await page.request.get('/api/setup')).json()).toEqual({ required: false })
    await page.goto('/setup')
    await expect(page).not.toHaveURL(/\/setup/)
  })

  await test.step('something is left behind for survived.spec.ts', async () => {
    const me = await signInQuietly(page, ADMIN)
    const apiKey = newKey(standIns.ai, { models: ['gpt-e2e'] })
    const account = await addKeyAccount(me, '留下的钥匙', apiKey)
    await me.api.post(`/workspaces/${me.workspace}/pools`, { name: '留下的号池', use: 'gateway', account_ids: [account.id] })
    const left: LeftBehind = { apiKey, appKey: await newApp(me, '留下的应用') }
    writeFileSync(join(process.env.E2E_SHARED ?? '/shared', LEFT_BEHIND), JSON.stringify(left))
  })
})
