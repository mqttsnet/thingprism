import { type Page } from '@playwright/test'

import type { GitHubAccount } from '../stand-ins/github'
import { Authenticator } from './authenticator'
import { dialog, expect, fillSignIn, open, signInQuietly, test } from './support'

const HOME = /\/w\/[0-9a-f-]{36}\/overview$/

async function signOut(page: Page) {
  await page.getByRole('button', { name: '我的账户' }).click()
  await dialog(page).getByRole('button', { name: '退出登录' }).click()
  await expect(page).toHaveURL(/\/login/)
}

test('with a password: wrong, right, out again and back to where one wanted to go', async ({ page, newUser }) => {
  const user = await newUser()
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await fillSignIn(page, { ...user, password: 'definitely-wrong' })
  await expect(page.getByText('邮箱或密码不正确')).toBeVisible()
  await fillSignIn(page, user)
  await expect(page).toHaveURL(HOME)
  const pools = page.url().replace(/overview$/, 'pools')

  await test.step('a write without the CSRF header is refused', async () => {
    const answer = await page.request.post('/api/auth/logout')
    expect(answer.status()).toBe(403)
    expect(((await answer.json()) as { error: { code: string } }).error.code).toBe('csrf_failed')
  })

  await signOut(page)
  await page.goto(pools)
  await expect(page).toHaveURL(/\/login\?redirect=/)
  await fillSignIn(page, user)
  await expect(page).toHaveURL(pools)
  expect((await page.request.get('/api/workspaces/00000000-0000-7000-8000-000000000000')).status()).toBe(404)
})

test('with GitHub: only for whoever has linked it, the same address is no proof', async ({ page, newUser, standIns }) => {
  const user = await newUser()
  const viaGitHub = async (account: GitHubAccount, answer: 'Authorize' | 'Cancel' = 'Authorize') => {
    standIns.github.account = account
    await page.getByRole('button', { name: '用 GitHub 登录' }).click()
    await expect(page.getByRole('heading', { name: 'Authorize ThingPrism' })).toBeVisible()
    await page.getByRole('link', { name: answer }).click()
  }
  const id = Number.parseInt(user.email.slice(5, 11), 16)
  const mine = { id, login: `gh-${id}`, name: user.name, emails: [{ email: user.email, verified: true }] }

  await page.goto('/login')
  await viaGitHub(mine, 'Cancel')
  await expect(page.getByText('已取消授权')).toBeVisible()
  await viaGitHub({ id: id + 1, login: 'stranger', name: 'Stranger', emails: [{ email: 'stranger@elsewhere.test', verified: true }] })
  await expect(page.getByText('没有找到与这个账号对应的用户')).toBeVisible()
  // Anybody can write down any address when an account is made: it leads nowhere until it was proven here.
  await viaGitHub(mine)
  await expect(page.getByText('这个邮箱在这里还没有验证过')).toBeVisible()
  await fillSignIn(page, user)
  await expect(page).toHaveURL(HOME)
  await page.goto(page.url().replace(/overview$/, 'settings/sign-in'))
  const method = page.getByTestId('method-github')
  await method.getByRole('button', { name: '绑定' }).click()
  await page.getByRole('link', { name: 'Authorize' }).click()
  await expect(method).toContainText(mine.login)

  await signOut(page)
  await viaGitHub(mine)
  await expect(page).toHaveURL(HOME)
  await signOut(page)
  await page.goto('/api/auth/oauth/github/callback?code=forged&state=forged')
  await expect(page).toHaveURL(/\/login/)
  await expect(page.getByText('授权已过期')).toBeVisible()
  expect(standIns.github.tokenExchanges.every(Boolean)).toBe(true)
})

test('with a second step: an authenticator, and a recovery code once', async ({ page, newUser }) => {
  test.setTimeout(120_000)
  const user = await newUser()
  const me = await signInQuietly(page, user)
  await open(page, me, 'settings/security')
  const card = page.getByTestId('mfa-card')
  await card.getByRole('button', { name: '开启', exact: true }).click()
  const box = dialog(page)
  await box.getByLabel('当前密码').fill(user.password)
  await box.getByRole('button', { name: '继续' }).click()
  const app = new Authenticator((await box.getByTestId('totp-secret').textContent())!.trim())
  await box.getByLabel('验证码', { exact: true }).fill(await app.next())
  await box.getByRole('button', { name: '开启', exact: true }).click()
  const codes = box.getByTestId('recovery-codes').locator('code')
  await expect(codes).toHaveCount(10)
  const recovery = await codes.allTextContents()
  await box.getByRole('button', { name: '我已保存' }).click()
  await expect(card).toContainText('两步验证已开启')

  const enter = async (code: string) => {
    await page.locator('input[name=one-time-code], input[name=recovery-code]').fill(code)
    await page.locator('button[type=submit]').click()
  }
  await signOut(page)
  await fillSignIn(page, user)
  await enter(app.wrong())
  await expect(page.getByText(/验证码不正确/)).toBeVisible()
  await enter(await app.next())
  await expect(page).toHaveURL(HOME)

  await signOut(page)
  await fillSignIn(page, user)
  await page.getByText('使用恢复码').click()
  await enter(recovery[0]!)
  await expect(page).toHaveURL(HOME)
  await signOut(page)
  await fillSignIn(page, user)
  await page.getByText('使用恢复码').click()
  await enter(recovery[0]!)
  await expect(page.getByText(/验证码不正确/)).toBeVisible()
})
