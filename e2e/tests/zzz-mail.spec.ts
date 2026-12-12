import { type Browser, type Page } from '@playwright/test'

import { ADMIN, closeToasts, expect, MOCK_PLATFORMS, nav, openWorkspace, test } from './support'

/**
 * Mail: an admin points ThingPrism at a mail server (the stand-in one in tools/mock-platforms,
 * which keeps every message), sends a test, invites someone by mail, and hears about it when they
 * join. Each member chooses which notifications they get.
 */

const INVITEE = { email: 'invitee@e2e.test', name: 'E2E 新同事', password: 'e2e-invitee-123' }

interface Caught {
  to: string[]
  subject: string
  text: string
}

async function caught(): Promise<Caught[]> {
  const response = await fetch(`${MOCK_PLATFORMS}/_mock/mail`)
  expect(response.ok).toBe(true)
  return (await response.json()) as Caught[]
}

async function mailTo(address: string, subject: string | RegExp): Promise<Caught> {
  let found: Caught | undefined
  await expect
    .poll(
      async () => {
        found = (await caught()).find(
          (m) => m.to.includes(address) && (typeof subject === 'string' ? m.subject.includes(subject) : subject.test(m.subject)),
        )
        return Boolean(found)
      },
      { timeout: 30_000, message: `mail to ${address}: ${subject}` },
    )
    .toBe(true)
  return found!
}

async function settingsPage(page: Page, label: string) {
  await nav(page, '设置')
  await page.getByRole('menuitem', { name: label, exact: true }).click()
}

async function guestPage(browser: Browser, link: string): Promise<Page> {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: 'zh-CN' })
  const page = await context.newPage()
  await closeToasts(page)
  await page.goto(new URL(link).pathname)
  return page
}

test('@fresh an admin sets up mail, invites by mail and hears when the invitee joins', async ({ page, browser }) => {
  await openWorkspace(page)

  await test.step('a test mail goes out with the form as it is', async () => {
    await settingsPage(page, '邮件服务')
    const form = page.getByTestId('mail-settings')
    await form.getByLabel('SMTP 服务器', { exact: true }).fill('mock-platforms')
    await form.getByText('不加密', { exact: true }).click()
    await form.getByLabel('端口', { exact: true }).fill('2525')
    await form.getByLabel('发件地址', { exact: true }).fill('notice@e2e.test')
    await expect(form.getByLabel('站点地址', { exact: true })).toHaveValue(new URL(page.url()).origin)

    await expect(page.getByLabel('测试收件地址')).toHaveValue(ADMIN.email)
    await page.getByTestId('mail-test').click()
    await expect(page.getByTestId('mail-test-result')).toContainText(`测试邮件已发给 ${ADMIN.email}`)
    const sent = await mailTo(ADMIN.email, '测试邮件')
    expect(sent.text).toContain('可以用这个邮件服务发信了')
  })

  await test.step('saved and switched on, the settings stay', async () => {
    await page.getByTestId('mail-save').click()
    await expect(page.getByText('已保存，邮件服务已启用')).toBeVisible()
    await page.reload()
    await expect(page.getByTestId('mail-settings').getByLabel('SMTP 服务器', { exact: true })).toHaveValue('mock-platforms')
    await expect(page.getByTestId('mail-settings').getByLabel('端口', { exact: true })).toHaveValue('2525')
  })

  let link = ''
  await test.step('an invitation goes out by mail', async () => {
    await settingsPage(page, '成员')
    await page.getByTestId('invite-member').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '邀请成员' })
    await dialog.getByLabel('限定邮箱', { exact: true }).fill(INVITEE.email)
    await expect(dialog.getByTestId('invite-send-email')).toHaveAttribute('aria-checked', 'true')
    await dialog.getByTestId('invite-create').click()
    await expect(dialog.getByTestId('invite-mailed')).toContainText(INVITEE.email)
    await dialog.getByRole('button', { name: '完成' }).click()

    const invitation = await mailTo(INVITEE.email, '邀请你加入 ThingPrism 工作区')
    link = invitation.text.match(/https?:\/\/\S+\/invite\/[\w-]+/)![0]
    await expect(async () => {
      await page.reload()
      await expect(
        page.getByTestId('invitation-row').filter({ hasText: INVITEE.email }).getByTestId('invitation-mail'),
      ).toContainText('邮件已发送', { timeout: 1_000 })
    }).toPass({ timeout: 30_000 })
  })

  await test.step('the invitee joins with the mailed link and the admin hears about it', async () => {
    const guest = await guestPage(browser, link)
    // The invitation is for this address, so the page fills it in.
    await expect(guest.locator('input[name=email]')).toHaveValue(INVITEE.email)
    await guest.locator('input[name=name]').fill(INVITEE.name)
    await guest.locator('input[name=password]').fill(INVITEE.password)
    await guest.getByTestId('invite-accept').click()
    await expect(guest).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
    await guest.context().close()

    const notice = await mailTo(ADMIN.email, `${INVITEE.name} 通过邀请加入了工作区`)
    expect(notice.text).toContain('/settings/members')
    expect(notice.text).toContain('/settings/notifications')
  })

  await test.step('recent mail shows what went out', async () => {
    await settingsPage(page, '邮件服务')
    const outbox = page.getByTestId('mail-outbox')
    await expect(outbox.getByTestId('outbox-row').filter({ hasText: INVITEE.email })).toContainText('已发送')
    await expect(outbox.getByTestId('outbox-row').filter({ hasText: '加入了工作区' })).toContainText('通知')
  })

  await test.step('each member turns off what they do not want', async () => {
    await settingsPage(page, '通知')
    const mail = page.getByRole('switch', { name: '有人通过邀请加入 · 邮件' })
    const live = page.getByRole('switch', { name: '有人通过邀请加入 · 实时提醒' })
    await expect(mail).toHaveAttribute('aria-checked', 'true')
    await mail.click()
    await expect(mail).toHaveAttribute('aria-checked', 'false')
    await page.reload()
    await expect(mail).toHaveAttribute('aria-checked', 'false')
    // Turning off the mail leaves the other ways on.
    await expect(live).toHaveAttribute('aria-checked', 'true')
  })
})
