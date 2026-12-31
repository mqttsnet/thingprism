import { addKeyAccount, EXITS, newApp, newKey, newProxyUser } from './keys'
import { dialog, expect, open, said, test } from './support'

test('a proxy: where it leads, who uses it, and nothing goes around it', async ({ page, owner, standIns, playwright }) => {
  const key = newKey(standIns.ai, { models: ['gpt-e2e'] })
  await addKeyAccount(owner, '走代理的', key)
  const proxy = newProxyUser(standIns.proxy, EXITS.losAngeles)
  await open(page, owner, 'proxies')

  await test.step('added with one line, its exit is found', async () => {
    await page.locator('.page-head').getByRole('button', { name: '添加代理' }).click()
    await dialog(page).getByLabel('地址').fill(proxy.address)
    await dialog(page).getByLabel('名字').fill('洛杉矶一号')
    await dialog(page).getByRole('button', { name: '检测并添加' }).click()
    const row = page.getByTestId('proxy-item').filter({ hasText: '洛杉矶一号' })
    await expect(row).toContainText('洛杉矶', { timeout: 20_000 })
    await expect(page.locator('body')).not.toContainText(proxy.password)
  })

  await test.step('given to the account, its requests come from there', async () => {
    await page.keyboard.press('Escape')
    await page.getByTestId('proxy-item').filter({ hasText: '洛杉矶一号' }).getByRole('button', { name: '分配给账号' }).click()
    await dialog(page).getByRole('checkbox').check()
    await dialog(page).getByRole('button', { name: '保存' }).click()
    await expect(dialog(page)).toHaveCount(0)
  })

  const app = await playwright.request.newContext({
    baseURL: process.env.E2E_BASE_URL,
    extraHTTPHeaders: { authorization: `Bearer ${await newApp(owner, '测试应用')}` },
  })
  const ask = () => app.post('/v1/chat/completions', { data: { model: 'gpt-e2e', messages: [{ role: 'user', content: '在吗' }] } })
  await test.step('a request through the gateway uses it', async () => {
    expect((await ask()).status()).toBe(200)
    expect(standIns.ai.chats(key).map((c) => c.via)).toEqual([proxy.user])
  })

  await test.step('when it is down the request fails; it never goes out directly', async () => {
    standIns.proxy.setDown(proxy.user, true)
    const refused = await ask()
    expect(refused.ok()).toBe(false)
    expect(standIns.ai.chats(key)).toHaveLength(1)
    // One failure is a hiccup, three in a row mean that it is down.
    const row = page.getByTestId('proxy-item').filter({ hasText: '洛杉矶一号' })
    for (const failed of [1, 2, 3]) {
      await row.getByRole('button', { name: '检测', exact: true }).click()
      await expect(row.getByRole('img', { name: new RegExp(`次检测，${failed} 次没连上`) })).toBeVisible({ timeout: 20_000 })
    }
    await expect(row).toContainText('连不上')
    await open(page, owner, 'accounts')
    await expect(page.getByTestId('account-item')).toContainText('代理连不上')
  })
  await app.dispose()
})

test('an exit in another country waits for a yes', async ({ page, owner, standIns }) => {
  const proxy = newProxyUser(standIns.proxy, EXITS.losAngeles)
  await owner.api.post(`/workspaces/${owner.workspace}/proxies`, { name: '会搬家的', address: proxy.address })
  await open(page, owner, 'proxies')
  const row = page.getByTestId('proxy-item').filter({ hasText: '会搬家的' })
  await expect(row).toContainText('洛杉矶', { timeout: 20_000 })

  standIns.proxy.moveTo(proxy.user, EXITS.tokyo)
  await row.getByRole('button', { name: '检测', exact: true }).click()
  await expect(row).toContainText('变成了日本', { timeout: 20_000 })
  await row.getByRole('button', { name: '没问题' }).click()
  await said(page, '「会搬家的」已确认')
  await expect(row).toContainText('东京')
})

test('a wrong password is said as such', async ({ page, owner, standIns }) => {
  const proxy = newProxyUser(standIns.proxy, EXITS.tokyo)
  await open(page, owner, 'proxies')
  await page.locator('.page-head').getByRole('button', { name: '添加代理' }).click()
  await dialog(page).getByLabel('地址').fill(proxy.address.replace(proxy.password, 'wrong'))
  await dialog(page).getByLabel('名字').fill('密码错了')
  await dialog(page).getByRole('button', { name: '检测并添加' }).click()
  await expect(page.getByTestId('proxy-item').filter({ hasText: '密码错了' })).toContainText('连不上', { timeout: 20_000 })
  // Its details open by themselves after it was added.
  await expect(page.getByText('代理不接受这个用户名和密码').first()).toBeVisible()
})
