import { signInToCodex } from './official-tools'
import { dialog, expect, open, type Person, signInQuietly, test } from './support'

test("one's own computer: connected with the link from the page, windows run there, it can be sent away and come back", async ({
  page,
  owner,
  desk,
  tools,
}) => {
  test.setTimeout(150_000)
  const ws = `/workspaces/${owner.workspace}`
  const row = page.getByTestId('device-item').filter({ has: page.getByText('desk', { exact: true }) })
  let line = ''

  await test.step('the page shows a link, and sees when it was used over there', async () => {
    await open(page, owner, 'settings/devices')
    await page.locator('.page-head').getByRole('button', { name: '连接电脑' }).click()
    const link = /https?:\/\/\S+\/connect#[\w-]+/
    await expect(dialog(page).getByTestId('pairing-link')).toContainText(link)
    line = `thingprism runner --join '${link.exec(await dialog(page).getByTestId('pairing-link').innerText())![0]}'`
    desk.run(line)
    await expect(dialog(page)).toContainText('「desk」连上了', { timeout: 30_000 })
    await dialog(page).getByRole('button', { name: '完成' }).click()
    await expect(row).toBeVisible()
    expect(desk.terminal(), 'it says whose computer it becomes').toContain(owner.name)
  })

  await test.step('the link is worth nothing any more', async () => {
    desk.run(line)
    await expect.poll(() => desk.terminal(), { timeout: 20_000 }).toContain('过期了、用过了或者不对')
  })

  await test.step('an account signed in there opens its window there, not on the server', async () => {
    const devices = await owner.api.get<{ id: string; name: string }[]>(`${ws}/devices`)
    await signInToCodex(owner, { id: devices.find((d) => d.name === 'desk')!.id, tools: desk.tools }, 'desk@example.com', 'pro', '我的电脑')
    const windows = (of: typeof tools) => of.calls('codex').filter((c) => c.mode === 'interactive').length
    const [here, there] = [windows(tools), windows(desk.tools)]
    await open(page, owner, 'work')
    await page.getByRole('button', { name: '新建窗口' }).first().click()
    await dialog(page).getByLabel('名字').fill('在我的电脑上')
    await dialog(page).getByLabel('文件夹', { exact: true }).fill('/data')
    await dialog(page).getByRole('button', { name: '创建并启动' }).click()
    await expect(page.getByRole('button', { name: '停止（在我的电脑上）' })).toBeVisible({ timeout: 30_000 })
    await expect.poll(() => windows(desk.tools), { timeout: 30_000 }).toBe(there + 1)
    expect(windows(tools)).toBe(here)
  })

  const connected = async () => (await owner.api.get<{ name: string; online: boolean }[]>(`${ws}/devices`)).some((d) => d.name === 'desk' && d.online)
  await test.step('sent away, it hears nothing more from this server', async () => {
    await open(page, owner, 'settings/devices')
    await row.getByRole('button', { name: 'desk' }).first().click()
    await page.getByRole('complementary').getByRole('button', { name: '断开' }).click()
    // An account is signed in there, so what becomes of it is asked.
    await dialog(page).getByRole('button', { name: /只断开/ }).click()
    await expect(row).toHaveCount(0)
    await expect.poll(connected, { timeout: 20_000 }).toBe(false)
    await expect.poll(() => desk.terminal(), { timeout: 60_000 }).toContain('这台电脑已经断开')
    // Once for the link that was used a second time, once for this.
    await expect.poll(() => desk.terminal().split(`[ended: ${line}]`).length - 1, { timeout: 20_000 }).toBe(2)
  })

  await test.step('and it comes back with a new link, with what it had', async () => {
    const { link } = await owner.api.post<{ link: string }>(`${ws}/devices/pairing`, {})
    desk.run(`thingprism runner --join '${link}'`)
    await expect.poll(connected, { timeout: 30_000 }).toBe(true)
  })
})

test('whoever leaves the team takes their computer along', async ({ owner, desk, newUser, browser }) => {
  test.setTimeout(90_000)
  const ws = `/workspaces/${owner.workspace}`
  const there = await browser.newContext({ baseURL: process.env.E2E_BASE_URL })
  const guest = await signInQuietly(await there.newPage(), await newUser('小王'))
  const { token } = await owner.api.post<{ token: string }>(`${ws}/invitations`, { role: 'member' })
  await guest.api.post(`/invitations/${token}/accept`, {})
  const { link } = await guest.api.post<{ link: string }>(`${ws}/devices/pairing`, {})
  desk.run(`thingprism runner --join '${link}'`)
  const seenBy = async (person: Person) => (await person.api.get<{ name: string; mine: boolean; os: string; tools: unknown[] }[]>(`${ws}/devices`)).find((d) => d.name === 'desk')
  await expect.poll(async () => (await seenBy(guest))?.tools.length ?? 0, { timeout: 30_000 }).toBeGreaterThan(0)
  expect(await seenBy(owner), 'others learn its name and nothing else').toMatchObject({ mine: false, os: '', tools: [] })

  const before = desk.terminal().length
  const { user_id } = (await owner.api.get<{ user_id: string; display_name: string }[]>(`${ws}/members`)).find((m) => m.display_name === '小王')!
  await owner.api.call('DELETE', `${ws}/members/${user_id}`)
  await expect.poll(() => desk.terminal().slice(before), { timeout: 30_000 }).toContain('这台电脑已经断开')
  expect(await seenBy(owner)).toBeUndefined()
  await there.close()
})
