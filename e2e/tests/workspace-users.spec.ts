import { type Page } from '@playwright/test'

import { MockMail } from './mock-services'
import { ADMIN, closeToasts, expect, openWorkspace, test } from './support'

/**
 * Registration with an emailed code, and the super admin's user management. Codes arrive at the
 * mail server in the Playwright container (mock-services.ts; e2e/run.sh points THINGPRISM_SMTP_* at
 * it). The admin from first-run setup is the super admin; the writer registers, the editor is
 * created by the admin. @persisted checks that settings, users and passwords survive a rebuild.
 */

const mail = new MockMail()
test.beforeAll(async () => {
  await mail.start()
})
test.afterAll(async () => {
  await mail.stop()
})

const WRITER = { email: 'writer@e2e.test', name: 'E2E Writer', password: 'writer-password-1', reset: 'writer-password-2' }
const EDITOR = { email: 'editor@e2e.test', name: 'E2E Editor', password: 'editor-password-1' }

async function signIn(page: Page, email: string, password: string) {
  await page.locator('input[name=email]').fill(email)
  await page.locator('input[name=password]').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
}

async function expectOwnWorkspace(page: Page, name: string) {
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  await expect(page.getByText(`${name} 的工作区`, { exact: true }).first()).toBeVisible()
  // The account menu names the workspace and the member's role in it.
  await page.getByRole('button', { name: '账户菜单' }).click()
  const role = page.getByText(`${name} 的工作区 · 所有者`, { exact: true })
  await expect(role).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(role).toBeHidden()
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: '账户菜单' }).click()
  await page.getByText('退出登录', { exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
}

/** Open 设置 → 系统 → `item`. */
async function adminPage(page: Page, item: '用户' | '注册与登录') {
  await page.getByRole('menuitem', { name: '设置', exact: true }).click()
  await page.getByRole('menuitem', { name: item, exact: true }).click()
  await expect(page.getByRole('heading', { name: item, level: 1 })).toBeVisible()
}

/** Turn registration on or off on 设置 → 系统 → 注册与登录. */
async function setRegistration(page: Page, open: boolean, domains: string) {
  await adminPage(page, '注册与登录')
  const settings = page.getByTestId('registration-settings')
  const toggle = settings.getByRole('switch', { name: '允许用邮箱验证码注册' })
  if ((await toggle.getAttribute('aria-checked')) !== String(open)) await toggle.click()
  await settings.getByLabel('限定邮箱域名').fill(domains)
  await settings.getByRole('button', { name: '保存' }).click()
  await expect(page.getByText(open ? '已开放注册' : '已关闭注册')).toBeVisible()
}

test('@fresh register with an emailed code; the super admin manages users', async ({ page, browser, baseURL }) => {
  await test.step('registration is closed until the super admin opens it', async () => {
    await page.goto('/login')
    await expect(page.getByRole('link', { name: '注册' })).toHaveCount(0)
    await page.goto('/register')
    await expect(page.getByText('暂未开放注册')).toBeVisible()
  })

  const adminContext = await browser.newContext({ baseURL, locale: 'zh-CN' })
  const admin = await adminContext.newPage()
  await closeToasts(admin)
  await test.step('the super admin opens registration for one domain and checks the mail server', async () => {
    await openWorkspace(admin)
    await setRegistration(admin, true, 'e2e.test')
    await admin.getByRole('button', { name: '给我发一封测试邮件' }).click()
    await expect(admin.getByText(`测试邮件已发到 ${ADMIN.email}`)).toBeVisible()
    expect(mail.to(ADMIN.email)).toHaveLength(1)
  })

  await test.step('an address outside the domain gets no code', async () => {
    await page.goto('/login')
    await page.getByRole('link', { name: '注册' }).click()
    await expect(page).toHaveURL(/\/register$/)
    await expect(page.getByText('仅限 @e2e.test 邮箱')).toBeVisible()
    await page.locator('input[name=email]').fill('outsider@elsewhere.test')
    await page.getByRole('button', { name: '获取验证码' }).click()
    await expect(page.getByText(/只能使用 .*e2e\.test.* 邮箱注册/)).toBeVisible()
    expect(mail.to('outsider@elsewhere.test')).toHaveLength(0)
  })

  await test.step('the writer registers with the mailed code and gets a workspace of their own', async () => {
    await page.locator('input[name=email]').fill(WRITER.email)
    await page.getByRole('button', { name: '获取验证码' }).click()
    await expect(page.getByText(`验证码已发到 ${WRITER.email}`)).toBeVisible()
    await expect(page.getByRole('button', { name: /秒后重发/ })).toBeDisabled()
    await expect.poll(() => mail.codeFor(WRITER.email)).toMatch(/^\d{6}$/)
    const code = mail.codeFor(WRITER.email)!

    await page.locator('input[name=display_name]').fill(WRITER.name)
    await page.locator('input[name=password]').fill(WRITER.password)
    await page.locator('input[name=code]').fill(String((Number(code) + 1) % 1_000_000).padStart(6, '0'))
    await page.getByRole('button', { name: '注册并进入' }).click()
    await expect(page.getByText(/验证码不正确/)).toBeVisible()

    await page.locator('input[name=code]').fill(code)
    await page.getByRole('button', { name: '注册并进入' }).click()
    await expectOwnWorkspace(page, WRITER.name)
    await page.getByRole('menuitem', { name: '设置', exact: true }).click()
    await expect(page.getByRole('menuitem', { name: '外观与账户', exact: true })).toBeVisible()
    await expect(page.getByRole('menuitem', { name: '用户', exact: true })).toHaveCount(0)
    expect((await page.request.get('/api/admin/users')).status()).toBe(403)
    await page.goto('/')
    await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  })

  const writerRow = admin.getByTestId('user-row').filter({ hasText: WRITER.email })
  await test.step('disabling the writer signs them out and keeps them out', async () => {
    await adminPage(admin, '用户')
    await expect(writerRow).toContainText(WRITER.name)
    await writerRow.getByRole('button', { name: '停用' }).click()
    await admin.getByRole('button', { name: '确认' }).click()
    await expect(writerRow).toContainText('已停用')

    await page.reload()
    await expect(page).toHaveURL(/\/login/)
    await signIn(page, WRITER.email, WRITER.password)
    await expect(page.getByText('邮箱或密码不正确')).toBeVisible()
  })

  await test.step('enabled again, the writer signs in', async () => {
    await writerRow.getByRole('button', { name: '启用' }).click()
    await expect(writerRow).not.toContainText('已停用')
    await signIn(page, WRITER.email, WRITER.password)
    await expectOwnWorkspace(page, WRITER.name)
  })

  await test.step("resetting the writer's password signs them out", async () => {
    await writerRow.getByRole('button', { name: '重置密码' }).click()
    await admin.getByLabel('新密码').fill(WRITER.reset)
    await admin.getByRole('button', { name: '重置', exact: true }).click()
    await expect(admin.getByText(`已重置 ${WRITER.name} 的密码`)).toBeVisible()

    await page.reload()
    await expect(page).toHaveURL(/\/login/)
    await signIn(page, WRITER.email, WRITER.password)
    await expect(page.getByText('邮箱或密码不正确')).toBeVisible()
    await signIn(page, WRITER.email, WRITER.reset)
    await expectOwnWorkspace(page, WRITER.name)
  })

  await test.step('the super admin creates a user directly', async () => {
    await admin.getByRole('button', { name: '新建用户' }).click()
    await admin.getByLabel('邮箱', { exact: true }).fill(EDITOR.email)
    await admin.getByLabel('名称', { exact: true }).fill(EDITOR.name)
    await admin.getByLabel('初始密码').fill(EDITOR.password)
    await admin.getByRole('button', { name: '创建', exact: true }).click()
    await expect(admin.getByText(`已创建 ${EDITOR.name}`)).toBeVisible()
    await expect(admin.getByTestId('user-row').filter({ hasText: EDITOR.email })).toBeVisible()
  })

  await test.step('closing registration hides the sign-up page again', async () => {
    await setRegistration(admin, false, 'e2e.test')
    await signOut(page)
    await expect(page.getByRole('link', { name: '注册' })).toHaveCount(0)
    await page.goto('/register')
    await expect(page.getByText('暂未开放注册')).toBeVisible()
  })

  await adminContext.close()
})

test('@persisted registration settings, users and passwords survive a rebuild', async ({ page }) => {
  await page.goto('/register')
  await expect(page.getByText('暂未开放注册')).toBeVisible()

  await page.goto('/login')
  await signIn(page, WRITER.email, WRITER.reset)
  await expectOwnWorkspace(page, WRITER.name)
  await signOut(page)

  await signIn(page, EDITOR.email, EDITOR.password)
  await expectOwnWorkspace(page, EDITOR.name)
  await signOut(page)

  await signIn(page, ADMIN.email, ADMIN.password)
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  await adminPage(page, '注册与登录')
  await expect(page.getByLabel('限定邮箱域名')).toHaveValue('e2e.test')
  await adminPage(page, '用户')
  for (const email of [ADMIN.email, WRITER.email, EDITOR.email]) {
    await expect(page.getByTestId('user-row').filter({ hasText: email })).toBeVisible()
  }
})
