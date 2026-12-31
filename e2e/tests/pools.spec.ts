import { addKeyAccount, newKey } from './keys'
import { chooseOption, dialog, expect, open, type Person, said, test } from './support'

test('a pool for the gateway: made, ordered, pinned, dissolved', async ({ page, owner, standIns }) => {
  const ids = new Map<string, string>()
  for (const name of ['主力', '第二', '第三']) {
    const account = await addKeyAccount(owner, name, newKey(standIns.ai, { models: ['gpt-e2e'] }))
    ids.set(name, account.id)
  }
  await open(page, owner, 'pools')
  await page.locator('.page-head').getByRole('button', { name: '新建号池' }).click()
  await dialog(page).getByLabel('名字').fill('网关池')
  await chooseOption(page, '放哪种账号', 'API Key · 给网关用')
  for (const box of await dialog(page).getByRole('checkbox').all()) await box.check()
  await dialog(page).getByRole('button', { name: '创建' }).click()
  await said(page, '已创建「网关池」')

  const members = page.locator('.member .name')
  await expect(members).toHaveText(['主力', '第二', '第三'])

  await test.step('the order is kept', async () => {
    await page.getByRole('button', { name: /按顺序/ }).click()
    await page.getByRole('button', { name: /调整 主力 的顺序/ }).press('ArrowDown')
    await expect(members).toHaveText(['第二', '主力', '第三'])
    await expect
      .poll(async () => (await pools(owner))[0]!.members.map((m) => m.account_id))
      .toEqual(['第二', '主力', '第三'].map((name) => ids.get(name)))
    await page.reload()
    await expect(members).toHaveText(['第二', '主力', '第三'])
    await expect(page.locator('.summary')).toContainText('第二')
  })

  await test.step('one account can be pinned', async () => {
    await page.locator('.member').filter({ hasText: '第三' }).getByRole('button', { name: '固定用它' }).click()
    await said(page, '一直用「第三」')
    await expect(page.locator('.summary')).toContainText('第三')
    await page.locator('.summary').getByRole('button', { name: '取消固定' }).click()
    await expect(page.locator('.summary')).toContainText('第二')
  })

  await test.step('dissolving it keeps the accounts', async () => {
    await page.getByRole('button', { name: '网关池 的更多操作' }).click()
    await page.getByRole('menuitem', { name: '删除号池' }).click()
    await expect(page.getByText('还没有号池')).toBeVisible()
    await expect.poll(() => pools(owner), { timeout: 20_000 }).toEqual([])
    await open(page, owner, 'accounts')
    await expect(page.getByTestId('account-item')).toHaveCount(3)
  })
})

const pools = (owner: Person) =>
  owner.api.get<{ members: { account_id: string }[] }[]>(`/workspaces/${owner.workspace}/pools`)
