import { randomBytes } from 'node:crypto'

import { type Page } from '@playwright/test'

import { ADMIN, dialog, expect, fillSignIn, open, signInQuietly, type StandIns, test } from './support'

const HOME = /\/w\/[0-9a-f-]{36}\/overview$/

test.afterEach(async ({ admin }) => {
  await admin.call('PUT', '/admin/system/registration', { mode: 'closed', approval_required: false, email_verification: true, domains: [] })
})

const somebody = (name: string) => ({ email: `guest-${randomBytes(4).toString('hex')}@e2e.test`, name, password: 'registered-pass-1' })

/** Fills the form in, with the code that arrives by mail. */
async function signUp(page: Page, standIns: StandIns, user: ReturnType<typeof somebody>) {
  await page.locator('input[name=email]').fill(user.email)
  await page.getByRole('button', { name: '获取验证码' }).click()
  await expect(page.getByText(`验证码已发到 ${user.email}`)).toBeVisible()
  await expect.poll(() => standIns.mail.codeFor(user.email)).toMatch(/^\d{6}$/)
  await page.locator('input[name=display_name]').fill(user.name)
  await page.locator('input[name=password]').fill(user.password)
  await page.locator('input[name=code]').fill(standIns.mail.codeFor(user.email)!)
  await page.locator('button[type=submit]').click()
}

test('closed until the super admin opens it; then a new user waits for approval', async ({ page, admin, standIns, browser }) => {
  await page.goto('/register')
  await expect(page.getByText('暂未开放注册')).toBeVisible()

  const context = await browser.newContext({ baseURL: process.env.E2E_BASE_URL, locale: 'zh-CN' })
  const office = await context.newPage()
  const boss = await signInQuietly(office, ADMIN)
  await open(office, boss, 'settings/admin?tab=registration')
  const settings = office.getByTestId('registration-settings')
  await settings.getByRole('radio', { name: '开放' }).click()
  await settings.getByRole('switch', { name: '注册后要管理员通过' }).click()
  await settings.getByRole('button', { name: '更改' }).click()
  await dialog(office).getByRole('textbox').fill('e2e.test')
  await dialog(office).getByRole('button').last().click()
  await expect(settings).toContainText('@e2e.test')
  await expect.poll(() => admin.get('/register')).toMatchObject({ mode: 'open', approval: true, domains: ['e2e.test'] })

  await test.step('an address of another domain gets no code', async () => {
    await page.goto('/register')
    await page.locator('input[name=email]').fill('outsider@elsewhere.test')
    await page.getByRole('button', { name: '获取验证码' }).click()
    await expect(page.getByText(/只能使用 .*e2e\.test.* 邮箱注册/)).toBeVisible()
    expect(standIns.mail.to('outsider@elsewhere.test')).toHaveLength(0)
  })

  const user = somebody('新用户')
  await signUp(page, standIns, user)
  await expect(page.getByText('注册成功，等待审核')).toBeVisible()
  await page.goto('/login')
  await fillSignIn(page, user)
  await expect(page.getByText('账号正在等待管理员审核')).toBeVisible()

  await open(office, boss, 'settings/admin?tab=users')
  await office.getByRole('searchbox', { name: '搜索用户' }).fill(user.email)
  const row = office.locator(`[data-testid=user-row][data-email="${user.email}"]`)
  await expect(row, 'who decides sees the whole address').toContainText(user.email)
  await row.getByRole('button', { name: '通过' }).click()
  await expect(row).not.toContainText('待审核')
  await fillSignIn(page, user)
  await expect(page).toHaveURL(HOME)

  await test.step('turned off, they are signed out and stay out', async () => {
    await row.getByRole('button', { name: `${user.name} 的更多操作` }).click()
    await office.getByRole('menuitem', { name: '停用' }).click()
    await dialog(office).getByRole('button', { name: '停用' }).click()
    await expect(row).toContainText('已停用')
    await page.reload()
    await expect(page).toHaveURL(/\/login/)
    await fillSignIn(page, user)
    await expect(page.getByText('账号已停用，请联系管理员')).toBeVisible()
  })
  await context.close()
})

test('with a sign-up link only: the right one leads straight into a workspace of one’s own', async ({ page, admin, standIns }) => {
  await admin.call('PUT', '/admin/system/registration', { mode: 'invite', approval_required: false, email_verification: true, domains: [] })
  const { code } = await admin.post<{ code: string }>('/admin/signup-links', { note: 'E2E', max_uses: 1 })
  await page.goto(`/register?invite=${code}`)
  await expect(page.locator('input[name=invite]')).toHaveValue(code)
  await signUp(page, standIns, somebody('持链接的人'))
  await expect(page).toHaveURL(HOME)

  await page.context().clearCookies()
  await page.goto(`/register?invite=${code}`)
  await expect(page.getByText(/这个注册链接无效、已用完或已过期/)).toBeVisible()
})
