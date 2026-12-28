import { addKeyAccount, newKey } from '../keys'
import { expect, fillSignIn, open, test } from '../support'

const PAGES = ['overview', 'accounts', 'pools', 'proxies', 'work', 'usage', 'gateway', 'toolkit', 'notifications', 'settings/general', 'settings/appearance', 'settings/devices', 'settings/team', 'settings/logs', 'settings/about']

test('every page fits a phone', async ({ page, owner, standIns }) => {
  test.setTimeout(120_000)
  const account = await addKeyAccount(owner, '名字比较长的一把共用钥匙', newKey(standIns.ai, { models: ['gpt-e2e'] }))
  await owner.api.post(`/workspaces/${owner.workspace}/pools`, { name: '网关池', use: 'gateway', account_ids: [account.id] })
  const problems: string[] = []
  page.on('pageerror', (error) => problems.push(error.message))
  for (const path of PAGES) {
    await open(page, owner, path)
    await expect(page.getByRole('heading', { level: 1 }).last()).toBeVisible()
    const width = await page.evaluate(() => ({ page: document.documentElement.scrollWidth, screen: window.innerWidth }))
    expect(width.page, `${path} is wider than the screen`).toBeLessThanOrEqual(width.screen)
  }
  expect(problems).toEqual([])
})

test('the bar at the foot leads through the application', async ({ page, owner }) => {
  await open(page, owner, 'overview')
  const bar = page.getByRole('navigation').last()
  await bar.getByRole('link', { name: '账号' }).click()
  await expect(page).toHaveURL(/\/accounts$/)
  await bar.getByRole('link', { name: '更多' }).click()
  await page.getByRole('link', { name: '网关' }).click()
  await expect(page).toHaveURL(/\/gateway$/)
})

test.describe('in the phone app', () => {
  // The app opens the server in its own web view, whose user agent ends in this name (apps/mobile).
  test.use({ userAgent: 'Mozilla/5.0 (Linux; Android 15; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0 Mobile Safari/537.36 ThingPrismApp' })

  test('another server can be chosen, before and after signing in', async ({ page, newUser }) => {
    const asked: string[] = []
    // The app's own page of servers, which only exists inside the app.
    await page.route('https://localhost/**', (route) => {
      asked.push(route.request().url())
      return route.fulfill({ body: 'the list of servers', contentType: 'text/plain' })
    })
    await page.goto('/login')
    await page.getByRole('button', { name: /换一台服务器|切换服务器/ }).click()
    await expect(page.getByText('the list of servers')).toBeVisible()

    await page.goto('/login')
    await fillSignIn(page, await newUser())
    await page.getByRole('link', { name: '更多' }).click()
    await page.getByText(/换一台服务器|切换服务器/).click()
    await expect(page.getByText('the list of servers')).toBeVisible()
    expect(asked).toEqual(Array(2).fill('https://localhost/index.html?switch=1'))
  })
})
