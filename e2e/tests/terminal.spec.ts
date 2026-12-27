import { signInToCodex } from './official-tools'
import { dialog, expect, open, test } from './support'

test('the terminal of a window is seen and used in the page, and lives on without it', async ({ page, owner, desk }) => {
  test.setTimeout(120_000)
  const ws = `/workspaces/${owner.workspace}`
  const { link } = await owner.api.post<{ link: string }>(`${ws}/devices/pairing`, {})
  desk.run(`thingprism runner --join '${link}'`)
  const found = async () => (await owner.api.get<{ id: string; name: string; tools: unknown[] }[]>(`${ws}/devices`)).find((d) => d.name === 'desk' && d.tools.length)
  await expect.poll(async () => !!(await found()), { timeout: 30_000 }).toBe(true)
  await signInToCodex(owner, desk.tools, 'terminal@example.com', 'pro', '我的电脑', (await found())!.id)

  await open(page, owner, 'work')
  await page.getByRole('button', { name: '新建窗口' }).first().click()
  await dialog(page).getByLabel('名字').fill('看得见的')
  await dialog(page).getByLabel('文件夹', { exact: true }).fill('/data')
  await dialog(page).getByRole('button', { name: '更多选项' }).click()
  await dialog(page).getByLabel('用哪个终端打开').selectOption({ label: 'ThingPrism' })
  await dialog(page).getByRole('button', { name: '创建并启动' }).click()

  const look = page.getByRole('button', { name: '看画面' })
  await look.click({ timeout: 30_000 })
  const sheet = dialog(page)
  const screen = sheet.getByTestId('terminal')
  await expect(sheet.getByTestId('terminal-state')).toHaveText('已连上', { timeout: 20_000 })
  // The stand-in says nothing; what is typed comes back from the terminal itself, over there.
  await sheet.getByLabel('给它发一句话').fill('你好 desk')
  await sheet.getByRole('button', { name: '发送' }).click()
  await expect(screen).toContainText('你好 desk')

  await test.step('closed and opened again, it shows what was there', async () => {
    await sheet.getByRole('button', { name: '关闭' }).click()
    await expect(sheet).toHaveCount(0)
    await look.click()
    await expect(screen).toContainText('你好 desk')
  })
})
