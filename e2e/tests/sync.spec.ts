import type { Browser, Page } from '@playwright/test'

import { Api } from './api'
import { addKeyAccount, EXITS, newKey, newProxyUser } from './keys'
import { dialog, expect, open, type Person, test } from './support'

/** What compose.e2e.yaml sets both computers up with. */
const SETUP_TOKEN = 'e2e-home-setup-token'

interface Home {
  page: Page
  me: Person
  /** What the computer is called. */
  name: string
}

/** One of two computers with a ThingPrism of its own, and a browser that has it open. */
async function home(browser: Browser, name: string): Promise<Home> {
  const baseURL = `http://${name}:8736`
  const page = await (await browser.newContext({ baseURL, locale: 'zh-CN' })).newPage()
  const { request } = page.context()
  const up = () => request.get('/api/health').then((answer) => answer.ok(), () => false)
  await expect.poll(up, { timeout: 60_000, message: `${name} has started` }).toBe(true)
  const user = { email: `me@${name}.test`, name: '我', password: 'e2e-home-pass-1' }
  const api = new Api(request)
  await api.post('/setup', { setup_token: SETUP_TOKEN, email: user.email, display_name: user.name, password: user.password, workspace_name: '我的' })
  const [workspace] = await api.get<{ id: string }[]>('/workspaces')
  return { page, me: { ...user, workspace: workspace!.id, api }, name }
}

const state = (at: Home) => at.page.getByTestId('sync-state')
const computers = (at: Home) => at.page.getByTestId('sync-computer')
const accounts = async ({ me }: Home) => (await me.api.get<{ name: string }[]>(`/workspaces/${me.workspace}/accounts`)).map((a) => a.name).sort()

/** By itself: nobody presses anything, and the other one hears of it within seconds. */
const soon = { timeout: 30_000 }

async function enter(at: Home, link: string, action: string) {
  await at.page.getByTestId('sync-entry').fill(link)
  await at.page.getByRole('button', { name: '继续' }).click()
  await expect(dialog(at.page)).toContainText('它看不到名单的内容')
  await dialog(at.page).getByRole('button', { name: action }).click()
}

test('two computers keep one list, and the server between them cannot read it', async ({ page, owner, standIns, browser }) => {
  test.setTimeout(240_000)
  const one = await home(browser, 'home-one')
  const two = await home(browser, 'home-two')
  const ws = (at: Home) => `/workspaces/${at.me.workspace}`
  const proxy = newProxyUser(standIns.proxy, EXITS.tokyo)
  await one.me.api.post(`${ws(one)}/proxies`, { name: '东京一号', address: proxy.address })
  await addKeyAccount(one.me, '公司', newKey(standIns.ai, { models: ['gpt-e2e'] }))
  await addKeyAccount(two.me, '家里', newKey(standIns.ai, { models: ['gpt-e2e'] }))

  /** From the server's page, where the same person is signed in. */
  async function linkOfServer(): Promise<string> {
    await open(page, owner, 'settings/sync')
    await page.getByRole('button', { name: '用这台电脑' }).click()
    const link = page.getByTestId('sync-link')
    await expect(link).toContainText('/connect#sync/')
    return /https?:\/\/\S+#sync\/[\w-]+/.exec((await link.innerText()).replace(/\s/g, ' '))![0]
  }

  let code = ''
  await test.step('the first one begins the list and gets the recovery code', async () => {
    const link = await linkOfServer()
    await open(one.page, one.me, 'settings/sync')
    await one.page.getByTestId('sync-entry').fill('something else')
    await one.page.getByRole('button', { name: '继续' }).click()
    await expect(one.page.getByText('填服务器的地址，例如 sync.example.com')).toBeVisible()
    await enter(one, link, '开始同步')
    const shown = dialog(one.page).getByTestId('recovery-code')
    await expect(shown).toBeVisible()
    code = (await shown.locator('span').allInnerTexts()).join('-')
    expect(code).toMatch(/^([0-9A-Z]{4}-){6}[0-9A-Z]{4}$/)
    await dialog(one.page).getByRole('button', { name: '我存好了' }).click()
    await expect(state(one)).toContainText('已经一致')
    await expect(computers(one)).toHaveCount(1)
    await expect(computers(one)).toContainText('home-one')
  })

  await test.step('it lets the second one in, and the two lists become one', async () => {
    await one.page.getByRole('button', { name: '添加电脑' }).click()
    await dialog(one.page).getByLabel('你的密码').fill(one.me.password)
    await dialog(one.page).getByRole('button', { name: '生成链接' }).click()
    const link = (await dialog(one.page).getByTestId('sync-link').innerText()).match(/https?:\/\/\S+/)![0]
    await open(two.page, two.me, 'settings/sync')
    await enter(two, link, '加入')
    await expect(dialog(one.page)).toContainText('「home-two」加入了', soon)
    await dialog(one.page).getByRole('button', { name: '完成' }).click()
    await expect(two.page.getByTestId('sync-meeting')).toContainText('一共 2 个账号', soon)
    expect(await accounts(two)).toEqual(['家里'])
    await two.page.getByRole('button', { name: '合在一起' }).click()
    await expect(state(two)).toContainText('已经一致', soon)
    await expect.poll(() => accounts(two), soon).toEqual(['公司', '家里'])
    await expect.poll(() => accounts(one), soon).toEqual(['公司', '家里'])
  })

  await test.step('what changes on one is on the other soon, the name of a computer as well', async () => {
    const [account] = await two.me.api.get<{ id: string; name: string }[]>(`${ws(two)}/accounts`).then((all) => all.filter((a) => a.name === '公司'))
    await two.me.api.call('PATCH', `${ws(two)}/accounts/${account!.id}`, { name: '公司主号' })
    await expect.poll(() => accounts(one), soon).toEqual(['公司主号', '家里'])
    const own = (await one.me.api.get<{ id: string; kind: string }[]>(`${ws(one)}/devices`)).find((d) => d.kind === 'embedded')!
    await one.me.api.call('PATCH', `${ws(one)}/devices/${own.id}`, { name: '书房' })
    await expect(computers(two).filter({ hasText: '书房' })).toBeVisible(soon)
    await expect(computers(two).filter({ hasText: 'home-one' })).toHaveCount(0)
  })

  await test.step('the server counts the computers and knows nothing of the list', async () => {
    await open(page, owner, 'settings/sync')
    await expect(page.getByTestId('vault-kept')).toContainText('2')
    expect(await owner.api.get(`/workspaces/${owner.workspace}/accounts`)).toEqual([])
    const kept = JSON.stringify(await owner.api.get('/vault'))
    for (const secret of ['公司', '家里', '书房', proxy.user, proxy.password]) expect(kept).not.toContain(secret)
  })

  await test.step('one that is removed hears no more, and comes back with the recovery code', async () => {
    await computers(one).filter({ hasText: 'home-two' }).getByRole('button', { name: '移除' }).click()
    await dialog(one.page).or(one.page.getByRole('alertdialog')).getByRole('button', { name: '移除' }).click()
    await expect(computers(one)).toHaveCount(1)
    // Without HTTPS a server cannot prove that it is the one of before, so this computer is told both.
    await expect(state(two)).toContainText('已经断开了这台电脑', soon)
    await enter(two, await linkOfServer(), '加入')
    await two.page.getByTestId('recovery-entry').fill('2345-6789-ABCD-EFGH-JKMN-PQRS-TVWX')
    await two.page.getByRole('button', { name: '打开', exact: true }).click()
    await expect(two.page.getByRole('alert').or(two.page.getByRole('status')).filter({ hasText: '恢复码' }).first()).toBeVisible()
    await two.page.getByTestId('recovery-entry').fill(code)
    await two.page.getByRole('button', { name: '打开', exact: true }).click()
    await expect(two.page.getByTestId('sync-meeting')).toContainText('其中 2 个两边都有', soon)
    await two.page.getByRole('button', { name: '合在一起' }).click()
    await expect(state(two)).toContainText('已经一致', soon)
    await expect(computers(one)).toHaveCount(2, soon)
    expect(await accounts(two)).toEqual(['公司主号', '家里'])
  })

  await one.page.context().close()
  await two.page.context().close()
})
