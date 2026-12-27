import { existsSync } from 'node:fs'
import { join } from 'node:path'

import { ADMIN, dialog, expect, open, signInQuietly, test } from './support'

/** What runs there has everything the server has: its key, its database, everybody's data. */
test("nobody but the super admin starts anything on the server's own computer", async ({ page, owner, tools, browser }) => {
  const ws = `/workspaces/${owner.workspace}`
  // A command that leaves something behind, in the folder the containers share.
  const leaves = (name: string) => ({ kind: 'mcp', text: `sh -c 'touch /opt/stand-ins/shared/${name}'` })
  const wasStarted = (name: string) => existsSync(join(process.env.E2E_SHARED ?? '/shared', name))
  const mine = `started-by-${owner.workspace}`
  const calls = tools.calls('codex').length

  await test.step('asked directly, the server refuses', async () => {
    const devices = await owner.api.get<{ id: string; is_this: boolean }[]>(`${ws}/devices`)
    const server = devices.find((d) => d.is_this)?.id
    for (const [method, path, body] of [
      ['POST', `${ws}/toolkit/check`, leaves(mine)],
      ['POST', `${ws}/sign-ins`, { provider: 'codex', method: 'device_code', device_id: server }],
      ['POST', `${ws}/sign-ins`, { provider: 'codex', method: 'device_code' }],
      ['POST', `${ws}/instances`, { name: '偷跑', provider: 'codex', device_id: server, working_dir: '/data', start: true }],
      ['PUT', `${ws}/devices/${server}/tools/codex`, { path: '/bin/sh', mode: 'cli' }],
      ['POST', `${ws}/devices/${server}/custom-tools`, { name: '偷跑', command: '/bin/sh' }],
    ] as const) {
      expect((await owner.api.refusal(method, path, body)).status, `${method} ${path}`).toBeGreaterThanOrEqual(400)
    }
  })

  await test.step('the page does not offer it either, but asks for a computer of their own', async () => {
    await open(page, owner, 'accounts')
    await page.getByRole('button', { name: '添加账号' }).first().click()
    await dialog(page).getByRole('button', { name: /OpenAI/ }).click()
    await expect(dialog(page)).toContainText('先连接一台电脑')
    await expect(dialog(page).getByRole('button', { name: '连接电脑' })).toBeVisible()
  })

  const context = await browser.newContext({ baseURL: process.env.E2E_BASE_URL })
  const admin = await signInQuietly(await context.newPage(), ADMIN)
  const theirs = `started-by-${admin.workspace}`
  await test.step('the super admin may, so the same command does arrive there', async () => {
    await admin.api.post(`/workspaces/${admin.workspace}/toolkit/check`, leaves(theirs)).catch(() => undefined)
    await expect.poll(() => wasStarted(theirs), { timeout: 20_000 }).toBe(true)
  })
  await context.close()
  expect(wasStarted(mine)).toBe(false)
  expect(tools.calls('codex').slice(calls).filter((c) => c.mode !== 'app-server')).toEqual([])
})
