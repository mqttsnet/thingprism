import { type Browser, type Page } from '@playwright/test'

import { closeToasts, expect, nav, openWorkspace, OPERATOR, test } from './support'

/**
 * Notifications and announcements reach people inside ThingPrism, mail or not: what happened
 * earlier in the run (the operator joining in zz-publishing.spec.ts) is in the admin's inbox, and an
 * admin's announcements reach the operator as a popup, a toast and a banner, each read once.
 */

const POPUP = { title: '周五 22:00 停机维护', body: '维护大约 30 分钟，期间不能发布。' }
const BANNER = { title: '新的发布规范已生效', body: '发布前先检查标签和封面。' }

async function settingsPage(page: Page, label: string) {
  await nav(page, '设置')
  await page.getByRole('menuitem', { name: label, exact: true }).click()
}

async function announce(page: Page, notice: { title: string; body: string }, display: string) {
  await page.getByTestId('announcement-new').click()
  const form = page.getByTestId('announcement-form')
  await form.locator('input[name=title]').fill(notice.title)
  await form.locator('textarea[name=body]').fill(notice.body)
  await form.getByText(display, { exact: true }).click()
  await page.getByTestId('announcement-save').click()
  await expect(form).toHaveCount(0)
  await expect(page.getByTestId('managed-announcement').filter({ hasText: notice.title })).toContainText('全体成员')
}

async function withdraw(page: Page, title: string) {
  await page.getByTestId('managed-announcement').filter({ hasText: title }).getByRole('button', { name: '撤回' }).click()
  await page.locator('.n-dialog').getByRole('button', { name: '撤回' }).click()
  await expect(page.getByTestId('managed-announcement').filter({ hasText: title })).toHaveCount(0)
}

/** The operator, in a browser of their own. Toasts stay up here: the test looks for them. */
async function operatorPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: 'zh-CN' })
  const page = await context.newPage()
  await page.goto('/')
  await page.locator('input[name=email]').fill(OPERATOR.email)
  await page.locator('input[name=password]').fill(OPERATOR.password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  return page
}

/** What a person does by coming back to the window: the app asks for news right away. */
async function comeBack(page: Page) {
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
}

test('@fresh the inbox, announcements and in-app alerts', async ({ page, browser }) => {
  test.setTimeout(90_000)
  await openWorkspace(page)

  await test.step('what happened earlier is in the inbox, without mail', async () => {
    const bell = page.getByTestId('notification-bell')
    await expect(bell).toHaveAttribute('aria-label', /^通知，\d+ 条未读$/)
    await bell.click()
    const panel = page.getByTestId('notification-panel')
    await expect(panel.getByTestId('notification-item').filter({ hasText: `${OPERATOR.name} 通过邀请加入了工作区` })).toBeVisible()
    await panel.getByTestId('notifications-read-all').click()
    await expect(bell).toHaveAttribute('aria-label', '通知')
    await panel.getByRole('button', { name: '查看全部' }).click()
    await expect(page).toHaveURL(/\/notifications$/)
    await expect(page.getByTestId('inbox-item').filter({ hasText: `${OPERATOR.name} 通过邀请加入了工作区` })).toBeVisible()
  })

  await test.step('an admin publishes a popup announcement', async () => {
    await settingsPage(page, '公告')
    await announce(page, POPUP, '打开时弹窗')
  })

  const other = await operatorPage(browser)
  await test.step('the operator sees it once, when they open ThingPrism', async () => {
    const popup = other.getByTestId('announcement-popup')
    await expect(popup).toContainText(POPUP.title)
    await expect(popup).toContainText(POPUP.body)
    await other.getByTestId('announcement-acknowledge').click()
    await expect(popup).toHaveCount(0)

    await other.reload()
    await expect(other.getByTestId('announcements-panel')).toContainText(POPUP.title)
    await expect(popup).toHaveCount(0)
  })

  await test.step('a new banner arrives while the operator is in the app', async () => {
    await announce(page, BANNER, '页面顶部横幅')
    await comeBack(other)
    await expect(other.locator('.n-notification').filter({ hasText: `新公告：${BANNER.title}` })).toBeVisible()
    const banner = other.getByTestId('announcement-banner').filter({ hasText: BANNER.title })
    await expect(banner).toContainText(BANNER.body)

    await banner.locator('.n-alert__close').click()
    await expect(banner).toHaveCount(0)
    await other.reload()
    await expect(other.getByTestId('announcements-panel')).toContainText(BANNER.title)
    await expect(banner).toHaveCount(0)

    await other.getByTestId('announcements-panel').getByRole('button', { name: '查看全部' }).click()
    await other.locator('.n-tabs-tab').filter({ hasText: /^公告/ }).click()
    await expect(other.getByTestId('announcement').filter({ hasText: BANNER.title })).toBeVisible()
    await other.goBack()
  })

  await test.step('withdrawn announcements disappear for everyone', async () => {
    await withdraw(page, POPUP.title)
    await withdraw(page, BANNER.title)
    await expect(page.getByText('还没有发布过公告')).toBeVisible()
    await closeToasts(other)
    await other.reload()
    const panel = other.getByTestId('announcements-panel')
    await expect(panel.getByRole('button', { name: '查看全部' })).toBeVisible() // loaded
    await expect(panel).not.toContainText(POPUP.title)
    await expect(panel).not.toContainText(BANNER.title)
  })

  await other.context().close()
})
