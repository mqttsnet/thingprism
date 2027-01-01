import { randomBytes } from 'node:crypto'

import { addKeyAccount, EXITS, newKey, newProxyUser } from './keys'
import { signInToCodex } from './official-tools'
import { dialog, expect, open, signInQuietly, test } from './support'

test('accounts go to another computer in a locked file: the sign-in moves, it is never in two places', async ({
  page,
  owner,
  standIns,
  computer,
  desk,
  newUser,
  browser,
}, info) => {
  test.setTimeout(150_000)
  const ws = `/workspaces/${owner.workspace}`
  const lock = randomBytes(9).toString('hex')
  const file = info.outputPath('accounts.tpx')
  const { id: proxy } = await owner.api.post<{ id: string }>(`${ws}/proxies`, {
    name: '洛杉矶一号',
    address: newProxyUser(standIns.proxy, EXITS.losAngeles).address,
  })
  const tool = await signInToCodex(owner, computer, 'moving@example.com', 'pro', '公司')
  await owner.api.call('PATCH', `${ws}/accounts/${tool}`, { proxy_id: proxy })
  await addKeyAccount(owner, '备用', newKey(standIns.ai, { models: ['gpt-e2e'] }))

  await test.step('taken along with its sign-in', async () => {
    await open(page, owner, 'accounts')
    const accounts = page.getByTestId('account-item')
    await expect(accounts).toHaveCount(2)
    for (const name of ['公司', '备用']) {
      const account = accounts.filter({ has: page.getByText(name, { exact: true }) })
      await account.scrollIntoViewIfNeeded()
      await account.getByRole('checkbox', { name: `选择 ${name}`, exact: true }).check()
    }
    await page.getByRole('button', { name: '导出…' }).click()
    const sheet = dialog(page)
    await expect(sheet).toContainText('导出 2 个账号')
    await sheet.getByRole('radio', { name: /一起搬过去/ }).click()
    await sheet.getByLabel('给文件设一个密码').fill(lock)
    await sheet.getByLabel('你在 ThingPrism 的密码').fill(owner.password)
    await sheet.getByRole('button', { name: '搬走并导出文件' }).click()
    await expect(sheet.getByRole('button', { name: '保存文件' })).toBeVisible({ timeout: 30_000 })
  })

  await test.step('interrupted before the file is saved, it is not used here and the bell leads back', async () => {
    await page.reload()
    await expect(page.getByTestId('account-item').filter({ hasText: '公司' })).not.toContainText('正常')
    await page.getByTestId('notification-bell').click()
    await expect(page.getByTestId('todo-item').filter({ hasText: '公司' })).toContainText('登录收好了，保存文件才算搬走')
    await page.getByRole('button', { name: '去确认' }).click()
    await expect(page.getByRole('dialog', { name: '通知' })).toHaveCount(0) // it leaves with a movement
    const saved = page.waitForEvent('download')
    await dialog(page).getByRole('button', { name: '保存文件' }).click()
    await (await saved).saveAs(file)
    await expect(dialog(page)).toContainText('登录已经搬走')
  })

  await test.step('here it is gone, and the bell asks how it went', async () => {
    await open(page, owner, 'accounts')
    await expect(page.getByTestId('account-item').filter({ hasText: '公司' })).not.toContainText('正常')
    await page.getByTestId('notification-bell').click()
    await expect(page.getByTestId('todo-item').filter({ hasText: '公司' })).toContainText('登录搬走了')
  })

  const there = await browser.newContext({ baseURL: process.env.E2E_BASE_URL, locale: 'zh-CN' })
  const theirs = await there.newPage()
  await test.step('over there: the wrong password opens nothing, the right one brings all of it', async () => {
    const other = await signInQuietly(theirs, await newUser('另一台电脑'))
    await desk.connect(other)
    await open(theirs, other, 'accounts')
    await theirs.getByRole('button', { name: '导入', exact: true }).first().click()
    await dialog(theirs).getByRole('button', { name: /文件/ }).click()
    const sheet = dialog(theirs)
    await sheet.locator('input[type=file]').setInputFiles(file)
    await sheet.getByLabel('文件密码').fill('not the password')
    await sheet.getByRole('button', { name: '打开', exact: true }).click()
    await expect(sheet.getByText(/密码不对/)).toBeVisible()
    await sheet.getByLabel('文件密码').fill(lock)
    await sheet.getByRole('button', { name: '打开', exact: true }).click()
    await expect(sheet).toContainText('带了登录，过来直接能用')
    await expect(sheet).toContainText('带了 API Key，直接能用')
    await sheet.getByRole('button', { name: '下一步：检查环境' }).click()
    await expect(sheet.getByRole('row', { name: /出口 IP/ })).toContainText('一致', { timeout: 30_000 })
    await sheet.getByRole('button', { name: '导入', exact: true }).click()
    await expect(sheet).toContainText('新增 2 个账号')
    await expect(sheet).toContainText('可以用了', { timeout: 30_000 })
    await sheet.getByRole('button', { name: '完成' }).click()
    const row = theirs.getByTestId('account-item').filter({ hasText: '公司' })
    await expect(row).toContainText('正常')
    await row.getByText('公司', { exact: true }).click()
    await expect(theirs.getByRole('complementary', { name: '公司' })).toContainText('洛杉矶一号')
  })
  await there.close()

  await test.step('it works over there: what was set aside here is deleted', async () => {
    await page.getByRole('button', { name: '去确认' }).click()
    await expect(page.getByRole('dialog', { name: '通知' })).toHaveCount(0) // it leaves with a movement
    await dialog(page).getByRole('button', { name: '那边能用了' }).click()
    await expect(dialog(page)).toContainText('电脑上的登录已经删掉')
    await dialog(page).getByRole('button', { name: '完成' }).click()
    await expect.poll(async () => (await owner.api.get<unknown[]>(`${ws}/transfer/moves`)).length).toBe(0)
  })
})
