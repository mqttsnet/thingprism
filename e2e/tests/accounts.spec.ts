import { AI_URL } from '../stand-ins'
import { addKeyAccount, newKey } from './keys'
import { signInToCodex } from './official-tools'
import { chooseOption, dialog, expect, open, said, test } from './support'

test('an API key is tried before it is kept, and never shown again', async ({ page, owner, standIns }) => {
  const key = newKey(standIns.ai, { models: ['gpt-e2e'] })
  await open(page, owner, 'accounts')

  await test.step('a key the service refuses stays in the form with the reason', async () => {
    await page.locator('.page-head').getByRole('button', { name: '添加账号' }).click()
    await dialog(page).getByRole('button', { name: /API Key/ }).click()
    await chooseOption(page, '哪一家', '其他')
    await dialog(page).getByLabel('名字').fill('测试中转')
    await dialog(page).getByLabel('接口地址').fill(AI_URL)
    await dialog(page).getByLabel('API Key', { exact: true }).fill('sk-wrong-key-0001')
    await dialog(page).getByRole('button', { name: '添加', exact: true }).click()
    await expect(dialog(page).getByText('服务商不认这个 Key')).toBeVisible()
  })

  await test.step('the right one is added', async () => {
    await dialog(page).getByRole('button', { name: '再试一次' }).click()
    await dialog(page).getByLabel('API Key', { exact: true }).fill(key)
    await dialog(page).getByRole('button', { name: '加载模型' }).click()
    await expect(dialog(page)).toContainText('1 个模型能对话')
    await dialog(page).getByRole('button', { name: '测试', exact: true }).click()
    await expect(dialog(page)).toContainText('能用，也会用工具')
    expect(await owner.api.get(`/workspaces/${owner.workspace}/accounts`), 'looking at it adds nothing').toEqual([])
    await dialog(page).getByRole('button', { name: '添加', exact: true }).click()
    await expect(dialog(page).getByText('添加好了')).toBeVisible()
    await dialog(page).getByRole('button', { name: '完成' }).click()
    const row = page.getByTestId('account-item')
    await expect(row).toHaveCount(1)
    await expect(row).toContainText('测试中转')
    await expect(row).toContainText(key.slice(-4))
  })

  await test.step('neither the page nor the API gives the key away', async () => {
    const answer = await owner.api.get(`/workspaces/${owner.workspace}/accounts`)
    expect(JSON.stringify(answer)).not.toContain(key)
    await expect(page.locator('body')).not.toContainText(key)
  })
})

test('a key that is not set right: the test says what to change, and one press changes it', async ({ page, owner, standIns }) => {
  const key = newKey(standIns.ai, { models: ['gpt-e2e', 'gpt-e2e-mini'] })
  const asked = () => standIns.ai.asked.filter((one) => one.key === key && one.method === 'POST').map((one) => one.path)
  const sheet = page.getByRole('dialog', { name: '测试「新中转」' })
  await open(page, owner, 'accounts')

  await test.step('added with the wrong protocol; that asks no model anything', async () => {
    await page.locator('.page-head').getByRole('button', { name: '添加账号' }).click()
    await dialog(page).getByRole('button', { name: /API Key/ }).click()
    await chooseOption(page, '哪一家', '其他')
    await dialog(page).getByLabel('名字').fill('新中转')
    await chooseOption(page, '接口协议', 'Anthropic Messages (/v1/messages)')
    await dialog(page).getByLabel('接口地址').fill(AI_URL)
    await dialog(page).getByLabel('API Key', { exact: true }).fill(key)
    await dialog(page).getByRole('button', { name: '添加', exact: true }).click()
    await dialog(page).getByRole('button', { name: '测一次能不能用' }).click()
    await expect(sheet).toContainText('会用掉几百个 token')
    expect(asked()).toEqual([])
  })

  await test.step('the test says so, and which one is right', async () => {
    await sheet.getByRole('button', { name: '测试', exact: true }).click()
    await expect(sheet).toContainText('接口协议选错了，它用的是 OpenAI Chat', { timeout: 20_000 })
  })

  await test.step('changed there, it works, with tools', async () => {
    const before = asked().length
    await sheet.getByRole('button', { name: '改成 OpenAI Chat 再测' }).click()
    await expect(sheet).toContainText('能用，也会用工具', { timeout: 20_000 })
    expect(asked().slice(before)).toEqual(Array(2).fill('/v1/chat/completions'))
    await sheet.getByRole('button', { name: '完成' }).click()
    await expect(sheet).toHaveCount(0)
  })

  await test.step('the account keeps it', async () => {
    await page.reload()
    await page.getByTestId('account-item').getByText('新中转', { exact: true }).click()
    await expect(page.getByRole('complementary')).toContainText('OpenAI Chat Completions')
  })
})

test('many keys at once: good lines are taken, bad ones stay with the reason', async ({ page, owner, standIns }) => {
  const first = newKey(standIns.ai, { models: ['gpt-e2e'] })
  const second = newKey(standIns.ai, { models: ['gpt-e2e'] })
  await open(page, owner, 'accounts')
  await page.getByRole('button', { name: '导入' }).click()
  await dialog(page).getByRole('button', { name: /批量粘贴 API Key/ }).click()
  await dialog(page).getByLabel('批量粘贴 API Key').fill(`${AI_URL} ${first} 一号\n这一行不是密钥\n${AI_URL} ${second} 二号`)
  await dialog(page).getByRole('button', { name: '导入' }).click()
  await expect(dialog(page).getByText(/第 2 行：/)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('account-item')).toHaveCount(2)
  await expect(page.getByTestId('account-item').filter({ hasText: '一号' })).toBeVisible()
  await expect(page.getByTestId('account-item').filter({ hasText: '二号' })).toBeVisible()
})

test('an account can be turned off and removed, and removing can be taken back', async ({ page, owner, standIns }) => {
  await addKeyAccount(owner, '备用钥匙', newKey(standIns.ai, { models: ['gpt-e2e'] }))
  await open(page, owner, 'accounts')
  const row = page.getByTestId('account-item')
  const menu = () => row.getByRole('button', { name: '备用钥匙 的更多操作' })

  await menu().click()
  await page.getByRole('menuitem', { name: '停用' }).click()
  await expect(row).toContainText('已停用')
  await menu().click()
  await page.getByRole('menuitem', { name: '启用' }).click()
  await expect(row).not.toContainText('已停用')

  await menu().click()
  await page.getByRole('menuitem', { name: '移除' }).click()
  await expect(row).toHaveCount(0)
  await page.getByRole('button', { name: '撤销' }).click()
  await expect(row).toHaveCount(1)

  await menu().click()
  await page.getByRole('menuitem', { name: '移除' }).click()
  await expect(row).toHaveCount(0)
  // Really gone once it can no longer be taken back.
  await expect.poll(() => owner.api.get<unknown[]>(`/workspaces/${owner.workspace}/accounts`), { timeout: 20_000 }).toEqual([])
  await page.reload()
  await expect(page.getByText('还没有账号')).toBeVisible()
})

test('signing in to an official tool: its own link, pasted back', async ({ page, owner, computer }) => {
  test.setTimeout(120_000)
  computer.tools.set({ email: 'work@example.com', plan: 'pro' })
  await open(page, owner, 'accounts')
  await page.locator('.page-head').getByRole('button', { name: '添加账号' }).click()
  await dialog(page).getByRole('button', { name: /OpenAI/ }).click()
  await dialog(page).getByLabel('名字').fill('公司')
  await dialog(page).getByRole('radio', { name: /复制链接/ }).click()
  await dialog(page).getByRole('button', { name: '生成登录链接' }).click()

  const link = new URL((await dialog(page).locator('code').first().innerText()).trim())
  expect(link.host).toBe('auth.openai.com')
  const back = `${link.searchParams.get('redirect_uri')}?code=e2e&state=${link.searchParams.get('state')}`
  await dialog(page).getByRole('textbox').last().fill(back)
  await dialog(page).getByRole('button', { name: '完成登录' }).click()
  await expect(dialog(page).getByText('添加好了')).toBeVisible({ timeout: 30_000 })
  await dialog(page).getByRole('button', { name: '完成' }).click()

  const row = page.getByTestId('account-item')
  await expect(row).toContainText('公司')
  await expect(row).toContainText('Pro')
  // What the official program says is left of its limits: 22 % and 40 % used.
  // It appears by itself, once the program has been asked.
  await expect(row).toContainText('78%', { timeout: 60_000 })
  await expect(row).toContainText('60%')
  // E-mail addresses are hidden until asked for.
  await expect(row).not.toContainText('work@example.com')
  await page.getByRole('button', { name: '显示邮箱' }).click()
  await expect(row).toContainText('work@example.com')
})

test('signing in with a code on another device', async ({ page, owner, computer }) => {
  computer.tools.set({ email: 'home@example.com', plan: 'plus', consent: false })
  await open(page, owner, 'accounts')
  await page.locator('.page-head').getByRole('button', { name: '添加账号' }).click()
  await dialog(page).getByRole('button', { name: /OpenAI/ }).click()
  await dialog(page).getByRole('button', { name: '其他方式' }).click()
  await dialog(page).getByRole('radio', { name: /设备码/ }).click()
  await dialog(page).getByRole('button', { name: '获取设备码' }).click()
  await expect(dialog(page).getByText('K7QD-M2XPW')).toBeVisible({ timeout: 20_000 })
  computer.tools.set({ email: 'home@example.com', plan: 'plus', consent: true })
  await expect(dialog(page).getByText('添加好了')).toBeVisible({ timeout: 30_000 })
  await dialog(page).getByRole('button', { name: '完成' }).click()
  await expect(page.getByTestId('account-item')).toContainText('Plus')
})

test('two-step codes of an account are shown here', async ({ page, owner, computer }) => {
  await signInToCodex(owner, computer, 'code@example.com')
  await open(page, owner, 'accounts')
  await page.getByTestId('account-item').getByRole('button').first().click()
  const details = page.getByRole('complementary')
  await details.getByRole('button', { name: '添加', exact: true }).click()
  await dialog(page).getByRole('textbox').fill('JBSWY3DPEHPK3PXP')
  await dialog(page).getByRole('button').last().click()
  await said(page, '已添加，密钥加密保存')
  // Covered until asked for, like the e-mail addresses.
  await details.getByRole('button', { name: '显示' }).click()
  await expect(page.getByTestId('otp-code')).toHaveText(/\d{3}\s?\d{3}/)
})
