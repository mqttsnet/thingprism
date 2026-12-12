import { createHmac } from 'node:crypto'

import { expect, test, type Page } from '@playwright/test'

import { openWorkspace } from './support'

/**
 * Two-step sign-in, the devices list and the security log (docs/security.md §4–§6). The super admin
 * creates a user, who turns on an authenticator, signs in with a code and with a recovery code; the
 * super admin then resets it and finds it all in the security log. Codes are computed here from the
 * secret the page shows, as an authenticator app would.
 */

const USER = { email: 'twostep@e2e.test', name: 'E2E Two Step', password: 'two-step-password-1' }

// ---------------------------------------------------------------- an authenticator app

function base32(secret: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  let bits = ''
  for (const char of secret.replace(/=+$/, '').toUpperCase()) bits += alphabet.indexOf(char).toString(2).padStart(5, '0')
  return Buffer.from(bits.match(/.{8}/g)!.map((byte) => parseInt(byte, 2)))
}

function codeAt(secret: string, step: number): string {
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(step))
  const mac = createHmac('sha1', base32(secret)).update(counter).digest()
  const offset = mac[19]! & 0xf
  return String((mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, '0')
}

const stepNow = () => Math.floor(Date.now() / 30_000)

/** The authenticator, remembering the last step used: the server takes each step only once. */
class Authenticator {
  private used = 0
  constructor(readonly secret: string) {}

  /** A code the server will take now: the current step, or the next one (within its window). */
  async next(page: Page): Promise<string> {
    while (this.used + 1 > stepNow() + 1) await page.waitForTimeout(1_000)
    this.used = Math.max(this.used + 1, stepNow())
    return codeAt(this.secret, this.used)
  }

  /** A six-digit code that is wrong at every step the server would accept now. */
  wrong(): string {
    const valid = new Set([-1, 0, 1, 2].map((d) => codeAt(this.secret, stepNow() + d)))
    let n = 0
    while (valid.has(String(n).padStart(6, '0'))) n += 1
    return String(n).padStart(6, '0')
  }
}

// ---------------------------------------------------------------- helpers

async function signIn(page: Page, email: string, password: string) {
  await page.locator('input[name=email]').fill(email)
  await page.locator('input[name=password]').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: '账户菜单' }).click()
  await page.getByText('退出登录', { exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
}

async function expectHome(page: Page) {
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  await expect(page.getByText(`${USER.name} 的工作区`, { exact: true }).first()).toBeVisible()
}

/** Open 设置 → `item`. */
async function settings(page: Page, item: string) {
  await page.getByRole('menuitem', { name: '设置', exact: true }).click()
  await page.getByRole('menuitem', { name: item, exact: true }).click()
  await expect(page.getByRole('heading', { name: item, level: 1 })).toBeVisible()
}

async function enterCode(page: Page, code: string) {
  await page.locator('input[name=one-time-code], input[name=recovery-code]').fill(code)
  await page.getByRole('button', { name: '验证并登录' }).click()
}

test('@fresh two-step sign-in with an authenticator and recovery codes', async ({ page, browser, baseURL }) => {
  const adminContext = await browser.newContext({ baseURL, locale: 'zh-CN' })
  const admin = await adminContext.newPage()

  await test.step('the super admin creates the user', async () => {
    await openWorkspace(admin)
    await settings(admin, '用户')
    await admin.getByRole('button', { name: '新建用户' }).click()
    await admin.getByLabel('邮箱', { exact: true }).fill(USER.email)
    await admin.getByLabel('名称', { exact: true }).fill(USER.name)
    await admin.getByLabel('初始密码').fill(USER.password)
    await admin.getByRole('button', { name: '创建', exact: true }).click()
    await expect(admin.getByText(`已创建 ${USER.name}`)).toBeVisible()
  })

  let app!: Authenticator
  let recovery: string[] = []
  await test.step('the user turns on two-step sign-in', async () => {
    await page.goto('/login')
    await signIn(page, USER.email, USER.password)
    await expectHome(page)
    await settings(page, '账号安全')
    await expect(page.getByTestId('device-row').filter({ hasText: '当前设备' })).toBeVisible()

    const card = page.getByTestId('mfa-card')
    await expect(card).toContainText('未开启')
    await card.getByRole('button', { name: '开启两步验证' }).click()
    const dialog = page.locator('.n-modal')
    await dialog.getByLabel('当前密码').fill('not-my-password')
    await dialog.getByRole('button', { name: '继续' }).click()
    await expect(dialog.getByText('当前密码不正确')).toBeVisible()
    await dialog.getByLabel('当前密码').fill(USER.password)
    await dialog.getByRole('button', { name: '继续' }).click()

    await expect(dialog.getByTestId('totp-qr')).toBeVisible()
    app = new Authenticator((await dialog.getByTestId('totp-secret').textContent())!.trim())
    await dialog.getByLabel('验证码').fill(app.wrong())
    await dialog.getByRole('button', { name: '开启', exact: true }).click()
    await expect(dialog.getByText(/验证码不正确/)).toBeVisible()
    await dialog.getByLabel('验证码').fill(await app.next(page))
    await dialog.getByRole('button', { name: '开启', exact: true }).click()

    await expect(dialog.getByText('两步验证已开启')).toBeVisible()
    recovery = await dialog.getByTestId('recovery-codes').locator('code').allTextContents()
    expect(recovery).toHaveLength(10)
    await dialog.getByRole('button', { name: '我已保存' }).click()
    await expect(card).toContainText('已开启')
    await expect(card).toContainText('还剩 10 个恢复码')
  })

  await test.step('signing in now asks for a code; a wrong one is counted', async () => {
    await signOut(page)
    await signIn(page, USER.email, USER.password)
    await expect(page.getByRole('heading', { name: '两步验证' })).toBeVisible()
    await enterCode(page, app.wrong())
    await expect(page.getByText('验证码不正确，还可以再试 4 次')).toBeVisible()
    await enterCode(page, await app.next(page))
    await expectHome(page)
  })

  await test.step('a recovery code signs in once', async () => {
    await signOut(page)
    await signIn(page, USER.email, USER.password)
    await page.getByText('使用恢复码').click()
    await enterCode(page, recovery[0]!.toUpperCase())
    await expectHome(page)

    await signOut(page)
    await signIn(page, USER.email, USER.password)
    await page.getByText('使用恢复码').click()
    await enterCode(page, recovery[0]!)
    await expect(page.getByText(/验证码不正确/)).toBeVisible()
    await enterCode(page, recovery[1]!)
    await expectHome(page)
    await settings(page, '账号安全')
    await expect(page.getByTestId('mfa-card')).toContainText('还剩 8 个恢复码')
    await expect(page.getByTestId('activity-row').filter({ hasText: '使用恢复码' })).toHaveCount(2)
    await expect(page.getByTestId('activity-row').filter({ hasText: '两步验证失败' }).first()).toBeVisible()
  })

  await test.step('the super admin resets it, which signs the user out', async () => {
    await settings(admin, '用户')
    const row = admin.getByTestId('user-row').filter({ hasText: USER.email })
    await expect(row.getByText('两步验证', { exact: true })).toBeVisible()
    await row.getByRole('button', { name: '更多' }).click()
    await admin.getByText('重置两步验证', { exact: true }).click()
    await admin.getByRole('dialog').getByRole('button', { name: '重置', exact: true }).click()
    await expect(admin.getByText(`已重置 ${USER.name} 的两步验证`)).toBeVisible()
    await expect(row.getByText('两步验证', { exact: true })).toHaveCount(0)

    await page.goto('/')
    await expect(page).toHaveURL(/\/login$/)
    await signIn(page, USER.email, USER.password)
    await expectHome(page)
  })

  await test.step('the security log shows what happened', async () => {
    await settings(admin, '安全日志')
    const rows = admin.getByTestId('security-row').filter({ hasText: USER.email })
    await expect(rows.filter({ hasText: '开启两步验证' })).toHaveCount(1)
    await expect(rows.filter({ hasText: '重置两步验证' })).toHaveCount(1)
    await expect(rows.filter({ hasText: '新建用户' })).toHaveCount(1)
    await admin.getByText('只看失败').click()
    await expect(rows.filter({ hasText: '两步验证失败' })).toHaveCount(2)
    await expect(rows.filter({ hasNotText: '失败' })).toHaveCount(0)
  })

  await test.step('pages carry the security headers', async () => {
    const home = await page.request.get('/')
    expect(home.headers()['content-security-policy']).toContain("frame-ancestors 'none'")
    expect(home.headers()['x-content-type-options']).toBe('nosniff')
    const api = await page.request.get('/api/health')
    expect(api.headers()['content-security-policy']).toBeUndefined()
    expect(api.headers()['x-frame-options']).toBe('DENY')
  })

  await adminContext.close()
})
