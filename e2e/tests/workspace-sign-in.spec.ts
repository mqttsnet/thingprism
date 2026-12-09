import { expect, test, type Page } from '@playwright/test'

import { MockServices, type GitHubAccount } from './mock-services'
import { ADMIN, nav, WORKSPACE } from './support'

/**
 * Signing in with GitHub, against the scripted GitHub Enterprise in the Playwright container
 * (mock-services.ts; e2e/run.sh points THINGPRISM_GITHUB_URL at it). Covers cancelling, an account
 * nobody has, the first sign-in matched by a verified address, a deep link, forged callbacks, and
 * binding an account whose address differs from the user's. The scripted GitHub checks the client
 * secret, the callback address and PKCE on every token exchange.
 */

const mock = new MockServices()
test.beforeAll(async () => {
  await mock.start()
})
test.afterAll(async () => {
  await mock.stop()
})

/** The admin's GitHub account: the admin's address is verified, but not primary. */
const ADMIN_ON_GITHUB: GitHubAccount = {
  id: 5001,
  login: 'e2e-admin',
  name: 'E2E Admin',
  emails: [
    { email: 'admin-personal@elsewhere.test', verified: true },
    { email: ADMIN.email, verified: true },
  ],
}
const ALT: GitHubAccount = { id: 5002, login: 'e2e-alt', name: 'Alt', emails: [{ email: 'alt@elsewhere.test', verified: true }] }
const STRANGER: GitHubAccount = {
  id: 5003,
  login: 'stranger',
  name: 'Stranger',
  emails: [{ email: 'stranger@e2e.test', verified: true }],
}

/** Click "使用 GitHub 登录" and answer the scripted GitHub's consent page as `account`. */
async function viaGitHub(page: Page, account: GitHubAccount, choice: 'Authorize' | 'Cancel' = 'Authorize') {
  mock.githubAccount = account
  await page.getByRole('button', { name: '使用 GitHub 登录' }).click()
  await expect(page.getByRole('heading', { name: 'Authorize ThingPrism' })).toBeVisible()
  await page.getByRole('link', { name: choice }).click()
}

async function expectHome(page: Page) {
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  await expect(page.getByText(WORKSPACE, { exact: true }).first()).toBeVisible()
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: '账户菜单' }).click()
  await page.getByText('退出登录', { exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
}

/** 设置 → 登录方式 */
async function signInMethods(page: Page) {
  await nav(page, '设置')
  await nav(page, '登录方式')
  await expect(page.getByRole('heading', { name: '登录方式', level: 1 })).toBeVisible()
}

test('@fresh sign in with GitHub and bind accounts', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)

  await test.step('cancelling at GitHub returns to the login page', async () => {
    await viaGitHub(page, ADMIN_ON_GITHUB, 'Cancel')
    await expect(page.getByText('已取消授权')).toBeVisible()
    await expect(page).toHaveURL(/\/login$/)
  })

  await test.step('an account no user has is refused', async () => {
    await viaGitHub(page, STRANGER)
    await expect(page.getByText('没有找到与这个账号对应的用户')).toBeVisible()
    await expect(page).toHaveURL(/\/login$/)
  })

  let home = ''
  await test.step('the first sign-in matches a verified address and binds the account', async () => {
    await viaGitHub(page, ADMIN_ON_GITHUB)
    await expectHome(page)
    home = new URL(page.url()).pathname
    await signInMethods(page)
    const github = page.getByTestId('method-github')
    await expect(github).toContainText('已绑定')
    await expect(github).toContainText('e2e-admin')
  })

  await test.step('a forged callback does not sign in', async () => {
    await signOut(page)
    await page.goto('/api/auth/oauth/github/callback?code=forged&state=forged')
    await expect(page.getByText('授权已过期')).toBeVisible()
    await expect(page).toHaveURL(/\/login$/)
  })

  await test.step('a deep link survives signing in with GitHub', async () => {
    await page.goto(`${home}/works`)
    await expect(page).toHaveURL(/\/login\?redirect=/)
    await viaGitHub(page, ADMIN_ON_GITHUB)
    await expect(page).toHaveURL(new RegExp(`${home}/works$`))
  })

  await test.step('unbind, then bind an account with another address', async () => {
    await signInMethods(page)
    const github = page.getByTestId('method-github')
    await github.getByRole('button', { name: '解除绑定' }).click()
    await page.getByRole('button', { name: '确认' }).click()
    await expect(github).toContainText('未绑定')

    mock.githubAccount = ALT
    await github.getByRole('button', { name: '绑定' }).click()
    await page.getByRole('link', { name: 'Authorize' }).click()
    await expect(page).toHaveURL(/\/settings\/sign-in$/)
    await expect(page.getByText('已绑定 GitHub')).toBeVisible()
    await expect(github).toContainText('e2e-alt')
  })

  await test.step('the bound account signs in; another GitHub account with the same address does not', async () => {
    await signOut(page)
    await viaGitHub(page, ADMIN_ON_GITHUB)
    await expect(page.getByText('已经绑定了另一个同类账号')).toBeVisible()
    await viaGitHub(page, ALT)
    await expectHome(page)
  })

  expect(mock.tokenExchanges.length).toBeGreaterThanOrEqual(5)
  expect(mock.tokenExchanges.every(Boolean)).toBe(true)
})

test('@persisted a bound GitHub account still signs in after a container rebuild', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await viaGitHub(page, ALT)
  await expectHome(page)
})
