import { readFile } from 'node:fs/promises'

import { type Browser, type Page } from '@playwright/test'

import { closeToasts, expect, mock, MOCK_PLATFORMS, nav, openWorkspace, OPERATOR, png, test } from './support'

/**
 * M4 acceptance (docs/claude-handoff.md): a platform account is added and logged in through its
 * browser on the server; a platform version is published with it by the embedded runner; a post
 * whose result the platform did not confirm waits for a person, who records it; 复盘 (M5) counts
 * the work once with both posts and tells a platform receipt from a member's record; a member joins
 * with an invitation link and can use only the accounts granted to them; and after the container
 * is rebuilt the account is still logged in and publishes again.
 *
 * The platforms are the stand-in sites of tools/mock-platforms (`mock-platforms` on the stack's
 * network, see deploy/compose/compose.e2e.yaml). Their login is kept in a session cookie, like many
 * real sites, so the @persisted test also checks that a login survives a browser restart.
 *
 * Named to run last: it needs the workspace from workbench.spec.ts and adds platform versions that
 * writing-variants.spec.ts would count.
 */

const ACCOUNT = '樱花主号'
const TITLE = '樱花季出游'
const TEXT = ['樱花开了，湖边很热闹。', '傍晚的湖面很安静。']
const PUBLISHED = 60_000

/** A JSON call with the CSRF header, the way the web client sends it. */
async function api<T>(page: Page, method: 'GET' | 'POST' | 'PUT', path: string, data?: unknown): Promise<T> {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'tp_csrf')?.value ?? ''
  const response = await page.request.fetch(path, {
    method,
    headers: { 'X-CSRF-Token': csrf, ...(Buffer.isBuffer(data) ? { 'content-type': 'application/octet-stream' } : {}) },
    data: data as never,
  })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

/**
 * A work with two pictures and its 小红书 version, made through the API: writing them in the
 * editor is what works.spec.ts and writing-variants.spec.ts cover.
 */
async function seed(page: Page, workspaceId: string): Promise<{ workId: string; variantId: string }> {
  const base = `/api/workspaces/${workspaceId}`
  const images = [
    await api<{ id: string }>(page, 'POST', `${base}/assets?filename=${encodeURIComponent('樱花.png')}`, png([240, 160, 180])),
    await api<{ id: string }>(page, 'POST', `${base}/assets?filename=${encodeURIComponent('湖面.png')}`, png([60, 140, 200])),
  ]
  const work = await api<{ id: string; documents: { id: string }[] }>(page, 'POST', `${base}/works`, { title: TITLE })
  const body = {
    type: 'doc',
    content: [
      { type: 'paragraph', content: [{ type: 'text', text: TEXT[0] }] },
      ...images.map((image) => ({ type: 'figure', attrs: { assetId: image.id, caption: '' } })),
      { type: 'paragraph', content: [{ type: 'text', text: TEXT[1] }] },
    ],
  }
  await api(page, 'POST', `${base}/documents/${work.documents[0]!.id}/revisions`, {
    title: TITLE,
    body,
    reason: 'save',
    draft_version: 1,
  })
  const withVariant = await api<{ documents: { id: string; kind: string }[] }>(page, 'POST', `${base}/works/${work.id}/variants`, {
    platforms: ['xiaohongshu'],
  })
  return { workId: work.id, variantId: withVariant.documents.find((d) => d.kind === 'variant')!.id }
}

/** A second work whose master took an AI suggestion, and its 小红书 version made after that. */
async function seedAi(page: Page, workspaceId: string): Promise<{ workId: string; variantId: string }> {
  const base = `/api/workspaces/${workspaceId}`
  const image = await api<{ id: string }>(page, 'POST', `${base}/assets?filename=${encodeURIComponent('陶杯.png')}`, png([90, 160, 150]))
  const work = await api<{ id: string; documents: { id: string }[] }>(page, 'POST', `${base}/works`, { title: AI_TITLE })
  const body = {
    type: 'doc',
    content: [
      { type: 'paragraph', content: [{ type: 'text', text: '青色的釉面，AI 帮忙润色了这段。' }] },
      { type: 'figure', attrs: { assetId: image.id, caption: '' } },
    ],
  }
  await api(page, 'POST', `${base}/documents/${work.documents[0]!.id}/revisions`, { title: AI_TITLE, body, reason: 'ai_accept', draft_version: 1 })
  const withVariant = await api<{ documents: { id: string; kind: string }[] }>(page, 'POST', `${base}/works/${work.id}/variants`, {
    platforms: ['xiaohongshu'],
  })
  return { workId: work.id, variantId: withVariant.documents.find((d) => d.kind === 'variant')!.id }
}

const AI_TITLE = '全网最低价的手作陶杯'

const card = (page: Page) => page.locator(`[data-testid=account-card][data-account="${ACCOUNT}"]`)
// Only this account's jobs: later specs publish with accounts of their own.
const jobs = (page: Page, status?: string) =>
  page.locator(`[data-testid=job-row]${status ? `[data-status=${status}]` : ''}`).filter({ hasText: ACCOUNT })

/**
 * Publish the 小红书 version from its editor with the one account, and land on the queue.
 * Semi-automatic is the dialog's default; `auto` lets the runner click publish too.
 */
async function publishFromEditor(page: Page, mode: 'auto' | 'semi' = 'auto') {
  await page.getByTestId('variant-publish').click()
  const dialog = page.locator('.n-modal').filter({ hasText: '用哪些账号' })
  await expect(dialog.getByTestId('publish-variant')).toHaveCount(1)
  // The only 小红书 account is ticked already.
  await expect(dialog.getByTestId(`pick-${ACCOUNT}`)).toHaveClass(/n-checkbox--checked/)
  await expect(dialog).toContainText(`→ ${ACCOUNT}`)
  await expect(dialog.getByTestId('publish-mode-semi')).toHaveClass(/n-radio-button--checked/)
  if (mode === 'auto') await dialog.getByTestId('publish-mode-auto').click()
  await expect(dialog.getByTestId('publish-submit')).toHaveText(mode === 'semi' ? '开始填写（1 条）' : '加入发布队列（1 条）')
  await dialog.getByTestId('publish-submit').click()
  await expect(page).toHaveURL(/\/publish\?view=active$/)
}

async function openVariant(page: Page, workspaceId: string, ids: { workId: string; variantId: string }) {
  await page.goto(`/w/${workspaceId}/works/${ids.workId}/variants/${ids.variantId}`)
  await expect(page.getByTestId('variant-publish')).toBeEnabled()
}

let seeded: { workId: string; variantId: string }

test('@fresh an account logs in through its browser and a platform version is published', async ({ page }) => {
  test.setTimeout(240_000)
  await mock('reset')
  const workspaceId = await openWorkspace(page)
  seeded = await seed(page, workspaceId)

  await test.step('adding an account opens its browser on the login page', async () => {
    await nav(page, '平台账号')
    await page.getByTestId('add-account').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '添加平台账号' })
    await dialog.getByTestId('account-platform').click()
    await page.locator('.n-base-select-option').filter({ hasText: /^小红书$/ }).click()
    await dialog.getByTestId('account-name').locator('input').fill(ACCOUNT)
    await dialog.getByTestId('account-save').click()
    await expect(page.getByTestId('browser-frame')).toBeVisible({ timeout: 30_000 })
  })

  await test.step('signing in on the page shown in the viewer activates the account', async () => {
    // The login page's only control is its sign-in button: Tab reaches it, Enter presses it.
    await page.getByTestId('browser-stage').focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('logged-in')).toBeVisible({ timeout: 20_000 })
    await page.getByTestId('viewer-done').click()
    await expect(card(page).getByTestId('account-status')).toHaveText('正常')
    expect((await mock('state')).logged_in.xiaohongshu).toBe(true)
  })

  await test.step('the version is published with the account and reaches the platform', async () => {
    await openVariant(page, workspaceId, seeded)
    await publishFromEditor(page)
    await page.goto(`/w/${workspaceId}/publish?view=done`)
    await expect(jobs(page, 'succeeded')).toHaveCount(1, { timeout: PUBLISHED })
    const [post] = (await mock('state')).posts.xiaohongshu!
    expect(post!.title).toBe(TITLE)
    expect(post!.text.split(/\s+/)).toEqual(TEXT)
    expect(post!.files).toEqual(['樱花.png', '湖面.png'])
  })

  await test.step('the job shows what was sent and each attempt', async () => {
    await jobs(page, 'succeeded').click()
    await expect(page.getByTestId('job-status')).toHaveText('已发布')
    await expect(page.getByTestId('job-post')).toContainText(TEXT[0]!)
    await expect(page.getByText('第 1 次 · 成功')).toBeVisible()
    await page.keyboard.press('Escape')
  })

  await test.step('a post the platform did not confirm waits for a person and is recorded by them', async () => {
    await mock('mode', { platform: 'xiaohongshu', mode: 'no-receipt' })
    await openVariant(page, workspaceId, seeded)
    await publishFromEditor(page)
    await page.goto(`/w/${workspaceId}/publish`)
    // The runner waits for the platform's confirmation before handing over.
    const waiting = jobs(page, 'awaiting_confirmation')
    await expect(waiting).toHaveCount(1, { timeout: 120_000 })
    await expect(page.getByTestId('stat-attention')).toHaveText('1')
    await waiting.click()
    await expect(page.getByText('不确定有没有发出去')).toBeVisible()
    // Retrying is not offered: it could publish twice.
    await expect(page.getByTestId('job-retry')).toHaveCount(0)
    await page.getByTestId('job-confirm').click()
    await page.getByTestId('confirm-url').locator('input').fill(`${MOCK_PLATFORMS}/xiaohongshu/new/note-manager`)
    await page.getByTestId('confirm-published').click()
    await expect(page.getByTestId('job-status')).toHaveText('已发布')
    await mock('mode', { platform: 'xiaohongshu', mode: 'normal' })
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('stat-attention')).toHaveText('0')
  })

  await test.step('the work page lists where it was published', async () => {
    await page.goto(`/w/${workspaceId}/works/${seeded.workId}`)
    await expect(page.getByTestId('work-publications')).toContainText(ACCOUNT)
    await expect(page.getByTestId('work-publications').getByText('已发布')).toHaveCount(2)
  })

  await test.step('复盘 shows one work with two posts and how each one is known to be out', async () => {
    await nav(page, '复盘')
    const works = page.getByTestId('insight-works')
    await expect(works.locator('strong')).toHaveText('1')
    await expect(works).toContainText('共 2 条发布任务')
    await expect(page.getByTestId('insight-succeeded')).toContainText('平台确认 1 · 送审中 0 · 人工确认 1')
    await expect(page.getByTestId('insight-work')).toHaveCount(1)
    await expect(page.getByTestId('insight-work')).toContainText(TITLE)
    await expect(page.getByTestId('insight-problem')).toContainText(['需要人工'])
    await expect(page.getByTestId('insight-account').filter({ hasText: ACCOUNT })).toContainText('需要人工')
    // No platform numbers yet (zzzzzz-metrics adds them): every metric says 未接入, nothing is estimated.
    await expect(page.getByTestId('insight-metrics').getByTestId('metric-missing')).toHaveCount(5)
  })

  await test.step('an admin exports a diagnostics package', async () => {
    await page.goto(page.url().replace(/\/insights.*$/, '/settings/about'))
    const card = page.getByTestId('diagnostics')
    await expect(card).toContainText('不包含 Cookie')
    const [file] = await Promise.all([page.waitForEvent('download'), card.getByRole('button', { name: '导出诊断包' }).click()])
    expect(file.suggestedFilename()).toMatch(/^thingprism-diagnostics-\d{8}-\d{4}\.zip$/)
    expect((await readFile(await file.path())).subarray(0, 2).toString()).toBe('PK')
  })

  await test.step('a semi-automatic post is filled in on the platform and waits for the member', async () => {
    await openVariant(page, workspaceId, seeded)
    await publishFromEditor(page, 'semi')
    await page.goto(`/w/${workspaceId}/publish`)
    const ready = jobs(page, 'awaiting_confirmation')
    await expect(ready).toHaveCount(1, { timeout: 120_000 })
    await expect(ready).toContainText('待你发布')
    // Filled in and left before the publish button: the platform got nothing.
    expect((await mock('state')).posts.xiaohongshu).toHaveLength(2)

    await nav(page, '工作台')
    const line = page.getByTestId('attention-item').filter({ hasText: '1 条已填好，等你发布' })
    await expect(line).toBeVisible()
    await line.getByRole('button', { name: '去发布' }).click()
    await ready.click()
    await expect(page.getByTestId('job-ready')).toContainText('已填好，等你发布')
    // The member opens the page the runner kept, filled in, in the viewer.
    await page.getByTestId('job-finish').click()
    await expect(page.getByTestId('browser-frame')).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('viewer-done').click()
    // Not published this time: the member drops it, and it never went out.
    await page.getByRole('button', { name: '放弃这条' }).click()
    await expect(page.getByTestId('job-status')).toHaveText('已取消')
    await page.keyboard.press('Escape')
    expect((await mock('state')).posts.xiaohongshu).toHaveLength(2)
  })

  await test.step('AI content is labelled and declared, and warnings are confirmed before publishing', async () => {
    const ai = await seedAi(page, workspaceId)
    await openVariant(page, workspaceId, ai)
    await expect(page.getByTestId('work-ai-label')).toContainText('含 AI 生成内容')
    await expect(page.getByTestId('variant-ai-label')).toBeVisible()
    // Made after the AI suggestion, the version declares it from the start.
    await expect(page.locator('.options')).toContainText('内容由 AI 生成')
    await expect(page.locator('[data-testid=variant-issue][data-code=absolute_wording]')).toBeVisible()
    await expect(page.locator('[data-testid=variant-issue][data-code=ai_undeclared]')).toHaveCount(0)

    await page.getByTestId('variant-publish').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '用哪些账号' })
    await expect(dialog.getByTestId('publish-rule-note')).toContainText('小红书的平台规则')
    await dialog.getByTestId('publish-mode-auto').click()
    await expect(dialog.getByTestId('publish-auto-warning')).toBeVisible()
    await dialog.getByTestId('publish-mode-semi').click()
    await dialog.getByTestId('publish-later').click()
    // The reason is on the dialog, and nothing is sent until the member confirms it.
    await expect(dialog.locator('[data-testid=publish-confirmation][data-code=absolute_wording]')).toContainText('绝对化用语')
    await expect(dialog.getByTestId('publish-submit')).toBeDisabled()
    await dialog.getByTestId('publish-acknowledge').click()
    await expect(dialog.getByTestId('publish-submit')).toBeEnabled()
    await dialog.getByTestId('publish-submit').click()
    await expect(page).toHaveURL(/\/publish\?view=active$/)

    const base = `/api/workspaces/${workspaceId}`
    const queued = await api<{ items: { id: string; work_id: string; status: string }[] }>(page, 'GET', `${base}/publish/jobs?work_id=${ai.workId}`)
    const job = queued.items.find((j) => j.work_id === ai.workId)!
    expect(job.status).toBe('scheduled')
    await api(page, 'POST', `${base}/publish/jobs/${job.id}/cancel`, {})
  })

  await test.step('an admin clears the AI label, and the audit log records it', async () => {
    const ai = await seedAi(page, workspaceId)
    await openVariant(page, workspaceId, ai)
    await page.getByTestId('work-ai-clear').click()
    await page.getByRole('button', { name: '去掉标记', exact: true }).last().click()
    await expect(page.getByTestId('work-ai-label')).toHaveCount(0)
    await nav(page, '设置')
    await page.getByRole('menuitem', { name: '操作记录', exact: true }).click()
    await expect(page.getByTestId('audit-row').filter({ hasText: '去掉 AI 生成内容标记' }).first()).toContainText(AI_TITLE)
  })
})

async function operatorPage(browser: Browser, link: string): Promise<Page> {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: 'zh-CN' })
  const page = await context.newPage()
  await closeToasts(page)
  await page.goto(new URL(link).pathname)
  return page
}

test('@fresh an invited operator joins with the link and uses only the accounts granted to them', async ({
  page,
  browser,
}) => {
  await openWorkspace(page)
  let link = ''

  await test.step('an admin creates an invitation link for an operator', async () => {
    await nav(page, '设置')
    await page.getByRole('menuitem', { name: '成员', exact: true }).click()
    await page.getByTestId('invite-member').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '邀请成员' })
    await dialog.getByTestId('invite-role').click()
    await page.locator('.n-base-select-option').filter({ hasText: /^运营/ }).click()
    await dialog.getByTestId('invite-create').click()
    link = (await dialog.getByTestId('invite-link').textContent())!.trim()
    expect(link).toMatch(/\/invite\/[\w-]+$/)
    await dialog.getByRole('button', { name: '完成' }).click()
    await expect(page.getByTestId('invitation-row').first()).toContainText('等待加入')
  })

  const other = await operatorPage(browser, link)
  await test.step('the link shows the workspace and role and creates the account', async () => {
    await expect(other.getByText('邀请你以运营身份加入')).toBeVisible()
    await other.locator('input[name=email]').fill(OPERATOR.email)
    await other.locator('input[name=name]').fill(OPERATOR.name)
    await other.locator('input[name=password]').fill(OPERATOR.password)
    await other.getByTestId('invite-accept').click()
    await expect(other).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
    await expect(other.getByText(new RegExp(`，${OPERATOR.name}$`))).toBeVisible()
  })

  await test.step('the link works only once', async () => {
    const again = await operatorPage(browser, link)
    await expect(again.getByTestId('invite-unusable')).toContainText('这个邀请已经用过了')
    await again.context().close()
  })

  await test.step('the operator sees the account but cannot use it until it is granted', async () => {
    await nav(other, '平台账号')
    await expect(card(other)).toContainText('未授权给你')
    await expect(card(other).getByRole('button', { name: '暂停' })).toHaveCount(0)

    await nav(page, '平台账号')
    await card(page).getByRole('button', { name: `${ACCOUNT} 的更多操作` }).click()
    await page.locator('.n-dropdown-option').filter({ hasText: '授权成员' }).click()
    const dialog = page.locator('.n-modal').filter({ hasText: '可以使用' })
    await dialog.getByText(OPERATOR.name).click()
    await dialog.getByRole('button', { name: '保存' }).click()
    await expect(dialog).toHaveCount(0)

    await other.reload()
    await expect(card(other)).not.toContainText('未授权给你')
    await expect(card(other).getByRole('button', { name: '暂停' })).toBeVisible()
  })

  await test.step('the audit log records who joined and the grant', async () => {
    await nav(page, '设置')
    await page.getByRole('menuitem', { name: '操作记录', exact: true }).click()
    await expect(page.getByTestId('audit-row').filter({ hasText: '加入工作区' })).toContainText(OPERATOR.name)
    await expect(page.getByTestId('audit-row').filter({ hasText: '授权账号' })).toContainText(ACCOUNT)
  })
  await other.context().close()
})

test('@persisted after a rebuild the account is still logged in and publishes again', async ({ page }) => {
  test.setTimeout(120_000)
  const workspaceId = await openWorkspace(page)

  await nav(page, '平台账号')
  await expect(card(page).getByTestId('account-status')).toHaveText('正常')

  await page.goto(`/w/${workspaceId}/publish?view=done`)
  await expect(jobs(page, 'succeeded')).toHaveCount(2)

  // The browser on the server starts again; the login kept in a session cookie must still work.
  await nav(page, '平台稿')
  await page.getByTestId('variant-row').filter({ hasText: TITLE }).click()
  await expect(page.getByTestId('variant-publish')).toBeEnabled()
  await publishFromEditor(page)
  await page.goto(`/w/${workspaceId}/publish?view=done`)
  await expect(jobs(page, 'succeeded')).toHaveCount(3, { timeout: PUBLISHED })
  expect((await mock('state')).posts.xiaohongshu).toHaveLength(3)
})
