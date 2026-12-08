import { expect, test, type Page } from '@playwright/test'

/**
 * `@fresh` runs against an empty data volume; `@persisted` runs after the container has been
 * recreated on the same volume (and database). e2e/run.sh drives both phases.
 */

const ADMIN = { email: 'admin@e2e.test', name: 'E2E Admin', password: 'e2e-password-123' }
const WORKSPACE = 'E2E 工作区'
const DATABASE = process.env.E2E_DATABASE ?? 'sqlite'

async function login(page: Page, password = ADMIN.password) {
  await page.locator('input[name=email]').fill(ADMIN.email)
  await page.locator('input[name=password]').fill(password)
  await page.getByRole('button', { name: '登录' }).click()
}

async function expectWorkspaceHome(page: Page) {
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  await expect(page.getByText(WORKSPACE, { exact: true }).first()).toBeVisible()
  await expect(page.getByText('所有者')).toBeVisible()
  await expect(page.getByText(new RegExp(`${DATABASE} · schema \\w+`))).toBeVisible()
  await expect(page.getByRole('menuitem', { name: '概览' })).toBeVisible()
}

test('@fresh first-run setup creates the owner and opens the workspace', async ({ page }) => {
  const token = process.env.E2E_SETUP_TOKEN
  expect(token, 'E2E_SETUP_TOKEN must be set').toBeTruthy()

  await page.goto('/')
  await expect(page).toHaveURL(/\/setup$/)

  await test.step('a wrong token is rejected', async () => {
    await page.locator('input[name=setup_token]').fill('not-the-token')
    await page.locator('input[name=email]').fill(ADMIN.email)
    await page.locator('input[name=display_name]').fill(ADMIN.name)
    await page.locator('input[name=password]').fill(ADMIN.password)
    await page.locator('input[name=workspace_name]').fill(WORKSPACE)
    await page.getByRole('button', { name: '创建并进入' }).click()
    await expect(page.getByText('初始化令牌不正确')).toBeVisible()
  })

  await test.step('the right token creates the owner and logs in', async () => {
    await page.locator('input[name=setup_token]').fill(token!)
    await page.getByRole('button', { name: '创建并进入' }).click()
    await expectWorkspaceHome(page)
    await expect(page.getByText(ADMIN.name)).toBeVisible()
  })

  await test.step('setup cannot run twice', async () => {
    const status = await page.request.get('/api/setup')
    expect(await status.json()).toEqual({ required: false })
  })
})

test('@fresh login, logout, deep links and CSRF', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)

  await test.step('a wrong password shows an error', async () => {
    await login(page, 'definitely-wrong')
    await expect(page.getByText('邮箱或密码不正确')).toBeVisible()
  })

  let home = ''
  await test.step('the right password opens the workspace', async () => {
    await login(page)
    await expectWorkspaceHome(page)
    home = new URL(page.url()).pathname
  })

  await test.step('state-changing API calls without the CSRF header are refused', async () => {
    const response = await page.request.post('/api/auth/logout')
    expect(response.status()).toBe(403)
    expect((await response.json()).error.code).toBe('csrf_failed')
    await page.reload()
    await expectWorkspaceHome(page)
  })

  await test.step('logout returns to the login page', async () => {
    await page.getByRole('button', { name: '账户菜单' }).click()
    await page.getByText('退出登录', { exact: true }).click()
    await expect(page).toHaveURL(/\/login$/)
  })

  await test.step('a deep link survives the login redirect', async () => {
    await page.goto(home)
    await expect(page).toHaveURL(/\/login\?redirect=/)
    await login(page)
    await expect(page).toHaveURL(new RegExp(`${home}$`))
    await expectWorkspaceHome(page)
  })

  await test.step('unknown workspaces are not found', async () => {
    const response = await page.request.get('/api/workspaces/00000000-0000-7000-8000-000000000000')
    expect(response.status()).toBe(404)
  })
})

test('@persisted account and workspace survive a container rebuild', async ({ page }) => {
  const status = await page.request.get('/api/setup')
  expect(await status.json()).toEqual({ required: false })

  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await login(page)
  await expectWorkspaceHome(page)

  const health = await (await page.request.get('/api/health')).json()
  expect(health).toMatchObject({ status: 'ok', database: DATABASE })
})
