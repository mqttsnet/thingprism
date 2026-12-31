import { addKeyAccount, newKey } from './keys'
import { dialog, expect, open, type Person, signInQuietly, test } from './support'

/** Somebody joins the owner's workspace with an invitation, through the API. */
async function invite(owner: Person, guest: Person, role: string) {
  const { token } = await owner.api.post<{ token: string }>(`/workspaces/${owner.workspace}/invitations`, { role })
  await guest.api.post(`/invitations/${token}/accept`, {})
  return { ...guest, workspace: owner.workspace }
}

test('an invitation by mail: the guest signs up with it and is in the team', async ({ page, owner, standIns, browser }) => {
  const mail = { enabled: true, host: 'e2e-runner', port: 2525, security: 'none', from_address: 'notice@e2e.test', site_url: 'http://thingprism:8736' }
  await owner.api.call('PUT', `/workspaces/${owner.workspace}/mail`, mail)
  const guest = `guest-${owner.email}`
  await open(page, owner, 'settings/team')
  await page.getByRole('button', { name: '邀请' }).click()
  await dialog(page).getByLabel('邮箱').fill(guest)
  await dialog(page).getByTestId('invite-create').click()
  await expect(dialog(page)).toContainText(`邀请正在发往 ${guest}`)
  await expect.poll(() => standIns.mail.to(guest).length, { timeout: 20_000 }).toBe(1)
  const link = standIns.mail.textFor(guest).match(/https?:\/\/\S+\/invite\/[\w-]+/)![0]

  const context = await browser.newContext({ locale: 'zh-CN' })
  const other = await context.newPage()
  await other.goto(link)
  await expect(other.locator('input[name=email]')).toHaveValue(guest)
  await other.locator('input[name=name]').fill('新同事')
  await other.locator('input[name=password]').fill('e2e-guest-pass-1')
  await other.getByTestId('invite-accept').click()
  await expect(other).toHaveURL(new RegExp(`/w/${owner.workspace}/`))
  await context.close()

  await page.keyboard.press('Escape')
  await page.reload()
  await expect(page.getByTestId('member-row')).toHaveCount(2)
  await expect(page.getByTestId('member-row').filter({ hasText: '新同事' })).toContainText('成员')
})

test('a viewer sees what is there and can change nothing', async ({ page, owner, newUser, standIns, browser }) => {
  const account = await addKeyAccount(owner, '共用的钥匙', newKey(standIns.ai, { models: ['gpt-e2e'] }))
  await owner.api.post(`/workspaces/${owner.workspace}/pools`, { name: '共用的号池', use: 'gateway', account_ids: [account.id] })
  const context = await browser.newContext({ baseURL: process.env.E2E_BASE_URL, locale: 'zh-CN' })
  const theirs = await context.newPage()
  const viewer = await invite(owner, await signInQuietly(theirs, await newUser('只看的人')), 'viewer')

  await test.step('the pages offer nothing to change', async () => {
    await open(theirs, viewer, 'accounts')
    await expect(theirs.getByTestId('account-item')).toContainText('共用的钥匙')
    await expect(theirs.getByRole('button', { name: '添加账号' })).toHaveCount(0)
    await expect(theirs.getByRole('button', { name: '共用的钥匙 的更多操作' })).toHaveCount(0)
    await open(theirs, viewer, 'pools')
    // A pool is there for those it was shared with.
    await expect(theirs.getByText('还没有号池')).toBeVisible()
    await expect(theirs.getByRole('button', { name: '新建号池' })).toHaveCount(0)
    await open(theirs, viewer, 'gateway')
    await expect(theirs.getByText('模型地址').first()).toBeVisible()
    await expect(theirs.getByRole('switch')).toHaveCount(0)
    await expect(theirs.getByRole('button', { name: '连接应用' })).toHaveCount(0)
    await open(theirs, viewer, 'settings/team')
    // Their own page: what the team gave them, and what it can see of them.
    await expect(theirs.getByRole('heading', { name: '团队能看到什么' })).toBeVisible()
    await expect(theirs.getByTestId('member-row')).toHaveCount(0)
    await expect(theirs.getByRole('button', { name: '邀请' })).toHaveCount(0)
  })

  await test.step('the server refuses it as well', async () => {
    const ws = `/workspaces/${owner.workspace}`
    for (const [method, path, body] of [
      ['POST', `${ws}/accounts`, { provider: 'custom', name: 'x', base_url: 'https://x.invalid/v1', api_key: 'sk-x' }],
      ['PATCH', `${ws}/accounts/${account.id}`, { name: 'x' }],
      ['DELETE', `${ws}/accounts/${account.id}`, undefined],
      ['POST', `${ws}/pools`, { name: 'x', use: 'gateway' }],
      ['POST', `${ws}/proxies`, { name: 'x', address: 'http://x.invalid:1' }],
      ['PUT', `${ws}/gateway`, { enabled: false, scope: 'local' }],
      ['POST', `${ws}/gateway/apps`, { name: 'x' }],
      ['POST', `${ws}/invitations`, { role: 'owner' }],
      ['GET', '/admin/users', undefined],
    ] as const) {
      expect((await viewer.api.refusal(method, path, body)).status, `${method} ${path}`).toBe(403)
    }
  })

  await test.step('removed from the team, the workspace is gone for them', async () => {
    await open(page, owner, 'settings/team')
    await page.getByTestId('member-row').filter({ hasText: '只看的人' }).click()
    await page.getByRole('complementary').getByRole('button', { name: '移出' }).click()
    await dialog(page).getByRole('button', { name: '移出' }).click()
    await expect(page.getByTestId('member-row')).toHaveCount(1)
    expect((await viewer.api.refusal('GET', `/workspaces/${owner.workspace}/accounts`)).status).toBe(404)
  })
  await context.close()
})
