import { randomUUID } from 'node:crypto'

import { type Page } from '@playwright/test'

import { expect, MOCK_PLATFORMS, nav, openWorkspace, png, test } from './support'

/**
 * Overseas platforms, published by the server through their official APIs. Here those APIs are the
 * stand-ins in tools/mock-platforms/official.py (THINGPRISM_OFFICIAL_ORIGINS points ThingPrism at
 * them); nothing talks to the real platforms.
 *
 * An admin registers the X and Facebook developer apps and the public address. Accounts are
 * authorized on the stand-in's 允许 page (X; Facebook, then a page is chosen) or with an app
 * password (Bluesky). A work goes out to X from the publish dialog and to Bluesky through the API,
 * with no browser and no runner. After a rebuild the authorizations are still there.
 *
 * Named to run last: zz-publishing's @persisted test counts only its own account's jobs.
 */

const TITLE = '京都赏樱三日'
const TEXT = ['清晨的哲学之道人很少，花瓣落在水面上。', '第二天去了醍醐寺，记得早点到。']
const X_ACCOUNT = 'X 旅行号'
const FB_ACCOUNT = 'Facebook 旅行号'
const BSKY_ACCOUNT = 'Bluesky 旅行号'
const PUBLISHED = 60_000

interface Official {
  posts: Record<string, { id: string; text: string; images?: number; target?: string; tags?: string[] }[]>
  authorized: Record<string, number>
}

async function official(): Promise<Official> {
  const response = await fetch(`${MOCK_PLATFORMS}/_mock/official`)
  expect(response.ok).toBe(true)
  return (await response.json()) as Official
}

async function api<T>(page: Page, method: 'GET' | 'POST', path: string, data?: unknown): Promise<T> {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'tp_csrf')?.value ?? ''
  const response = await page.request.fetch(path, {
    method,
    headers: { 'X-CSRF-Token': csrf, ...(Buffer.isBuffer(data) ? { 'content-type': 'application/octet-stream' } : {}) },
    data: data as never,
  })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

const card = (page: Page, name: string) => page.locator(`[data-testid=account-card][data-account="${name}"]`)
const app = (page: Page, platform: string) => page.locator(`[data-testid=official-app][data-platform=${platform}]`)
const jobs = (page: Page, account: string, status: string) =>
  page.locator(`[data-testid=job-row][data-status=${status}]`).filter({ hasText: account })

/** A work with two pictures and its X and Bluesky versions, made through the API. */
async function seed(page: Page, workspaceId: string): Promise<{ workId: string; x: string; bluesky: string }> {
  const base = `/api/workspaces/${workspaceId}`
  const images = [
    await api<{ id: string }>(page, 'POST', `${base}/assets?filename=${encodeURIComponent('哲学之道.png')}`, png([230, 170, 190])),
    await api<{ id: string }>(page, 'POST', `${base}/assets?filename=${encodeURIComponent('醍醐寺.png')}`, png([90, 150, 210])),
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
  await api(page, 'POST', `${base}/documents/${work.documents[0]!.id}/revisions`, { title: TITLE, body, reason: 'save', draft_version: 1 })
  const made = await api<{ documents: { id: string; kind: string; platform: string | null }[] }>(page, 'POST', `${base}/works/${work.id}/variants`, {
    platforms: ['x', 'bluesky'],
  })
  const variant = (platform: string) => made.documents.find((d) => d.kind === 'variant' && d.platform === platform)!.id
  return { workId: work.id, x: variant('x'), bluesky: variant('bluesky') }
}

/** 添加账号 with an official-API platform: no runner or proxy to choose. */
async function addAccount(page: Page, platform: string, name: string) {
  await page.getByTestId('add-account').click()
  const dialog = page.locator('.n-modal').filter({ hasText: '添加平台账号' })
  // Thirteen platforms: type to find one (the list only draws the options in view).
  await dialog.getByTestId('account-platform').click()
  await page.keyboard.type(platform)
  await page.locator('.n-base-select-option').filter({ hasText: new RegExp(`^${platform}$`) }).click()
  await expect(dialog.getByTestId('account-official-hint')).toBeVisible()
  await expect(dialog.getByText('浏览器运行在')).toHaveCount(0)
  await dialog.getByTestId('account-name').locator('input').fill(name)
  await dialog.getByTestId('account-save').click()
}

/** On the stand-in's authorization page: allow, and land back on 平台账号. */
async function allow(page: Page, workspaceId: string) {
  await expect(page).toHaveURL(/mock-platforms:9100\/official\//)
  await page.locator('#allow').click()
  await expect(page).toHaveURL(new RegExp(`/w/${workspaceId}/accounts$`))
}

test('@fresh accounts on overseas platforms are authorized and publish through official APIs', async ({ page }) => {
  test.setTimeout(180_000)
  const workspaceId = await openWorkspace(page)
  const origin = new URL(page.url()).origin

  await test.step('an admin registers the developer apps and the public address', async () => {
    await nav(page, '设置')
    await page.getByRole('menuitem', { name: '海外平台', exact: true }).click()
    await expect(app(page, 'x').getByTestId('official-app-status')).toHaveText('未接入')
    await expect(app(page, 'bluesky').getByTestId('official-app-status')).toHaveText('无需接入')

    await page.getByTestId('official-public-url').locator('input').fill(origin)
    await page.getByTestId('official-public-save').click()
    await expect(page.locator('.n-message').filter({ hasText: '已保存对外访问地址' })).toBeVisible()
    await expect(page.getByTestId('official-callback')).toHaveText(`${origin}/api/channels/callback`)

    for (const platform of ['x', 'facebook']) {
      await app(page, platform).getByTestId('official-app-edit').click()
      await app(page, platform).getByTestId('official-client-id').locator('input').fill(`e2e-${platform}-client`)
      await app(page, platform).getByTestId('official-client-secret').locator('input').fill(`e2e-${platform}-secret`)
      await app(page, platform).getByTestId('official-app-save').click()
      await expect(app(page, platform).getByTestId('official-app-status')).toHaveText('已接入')
    }
    await expect(app(page, 'x')).toContainText('e2e-x-client')
    await expect(app(page, 'x')).not.toContainText('e2e-x-secret')
  })

  await test.step('an X account is authorized on the platform and comes back ready', async () => {
    await nav(page, '平台账号')
    await addAccount(page, 'X', X_ACCOUNT)
    await allow(page, workspaceId)
    await expect(page.locator('.n-message').filter({ hasText: `「${X_ACCOUNT}」已授权，可以发布了` })).toBeVisible()
    await expect(card(page, X_ACCOUNT).getByTestId('account-status')).toHaveText('正常')
    await expect(card(page, X_ACCOUNT).getByTestId('account-connection')).toHaveText('@sakura_trip')
    await expect(card(page, X_ACCOUNT)).toContainText('官方接口')
    expect((await official()).authorized.x).toBe(1)
  })

  await test.step('a Facebook account is authorized, then a page is chosen', async () => {
    await addAccount(page, 'Facebook', FB_ACCOUNT)
    await allow(page, workspaceId)
    const dialog = page.locator('.n-modal').filter({ hasText: '发布到哪个主页' })
    await expect(dialog).toBeVisible()
    await dialog.getByText('樱花旅行主页', { exact: true }).click()
    await dialog.getByTestId('connect-target-save').click()
    await expect(dialog).toHaveCount(0)
    await expect(card(page, FB_ACCOUNT)).toContainText('樱花旅行主页')
    await expect(card(page, FB_ACCOUNT).getByTestId('account-status')).toHaveText('正常')
  })

  await test.step('a Bluesky account connects with an app password', async () => {
    await addAccount(page, 'Bluesky', BSKY_ACCOUNT)
    const dialog = page.locator('.n-modal').filter({ hasText: '连接 Bluesky 账号' })
    await dialog.getByTestId('connect-identifier').locator('input').fill('sakura.bsky.social')
    await dialog.getByTestId('connect-password').locator('input').fill('e2e-app-password')
    await dialog.getByTestId('connect-save').click()
    await expect(page.locator('.n-message').filter({ hasText: `「${BSKY_ACCOUNT}」已连接，可以发布了` })).toBeVisible()
    await expect(card(page, BSKY_ACCOUNT).getByTestId('account-status')).toHaveText('正常')
    await expect(card(page, BSKY_ACCOUNT).getByTestId('account-connection')).toHaveText('@sakura.bsky.social')
  })

  await test.step('the X version goes out from the publish dialog, the Bluesky one through the API', async () => {
    const seeded = await seed(page, workspaceId)
    await page.goto(`/w/${workspaceId}/works/${seeded.workId}/variants/${seeded.x}`)
    await expect(page.getByTestId('variant-publish')).toBeEnabled()
    await page.getByTestId('variant-publish').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '用哪些账号' })
    await expect(dialog.getByTestId(`pick-${X_ACCOUNT}`)).toHaveClass(/n-checkbox--checked/)
    await expect(dialog).not.toContainText('执行节点离线')
    await dialog.getByTestId('publish-submit').click()
    await expect(page).toHaveURL(/\/publish\?view=active$/)

    const accounts = await api<{ id: string; name: string }[]>(page, 'GET', `/api/workspaces/${workspaceId}/accounts`)
    await api(page, 'POST', `/api/workspaces/${workspaceId}/publish`, {
      request_key: `e2e-bluesky-${randomUUID()}`,
      items: [{ variant_id: seeded.bluesky, account_ids: [accounts.find((a) => a.name === BSKY_ACCOUNT)!.id] }],
    })

    await page.goto(`/w/${workspaceId}/publish?view=done`)
    await expect(jobs(page, X_ACCOUNT, 'succeeded')).toHaveCount(1, { timeout: PUBLISHED })
    await expect(jobs(page, BSKY_ACCOUNT, 'succeeded')).toHaveCount(1, { timeout: PUBLISHED })
    const { posts } = await official()
    expect(posts.x).toHaveLength(1)
    expect(posts.x![0]!.text).toContain(TEXT[0]!)
    expect(posts.x![0]!.images).toBe(2)
    expect(posts.bluesky).toHaveLength(1)
    expect(posts.bluesky![0]!.images).toBe(2)
  })

  await test.step('the job says how it went out', async () => {
    await jobs(page, X_ACCOUNT, 'succeeded').click()
    await expect(page.getByTestId('job-status')).toHaveText('已发布')
    await expect(page.locator('.n-drawer')).toContainText('官方接口')
  })
})

test('@persisted after a rebuild the authorizations are kept and X publishes again', async ({ page }) => {
  test.setTimeout(120_000)
  const workspaceId = await openWorkspace(page)
  await nav(page, '平台账号')
  await expect(card(page, X_ACCOUNT).getByTestId('account-status')).toHaveText('正常')
  await expect(card(page, X_ACCOUNT).getByTestId('account-connection')).toHaveText('@sakura_trip')
  await expect(card(page, FB_ACCOUNT)).toContainText('樱花旅行主页')

  // The publisher on the server starts again with the server; the sealed tokens still open.
  const base = `/api/workspaces/${workspaceId}`
  const done = await api<{ items: { document_id: string; account_id: string }[] }>(page, 'GET', `${base}/publish/jobs?platform=x`)
  const [last] = done.items
  await api(page, 'POST', `${base}/publish`, {
    request_key: `e2e-x-again-${randomUUID()}`,
    items: [{ variant_id: last!.document_id, account_ids: [last!.account_id] }],
  })
  await page.goto(`/w/${workspaceId}/publish?view=done`)
  await expect(jobs(page, X_ACCOUNT, 'succeeded')).toHaveCount(2, { timeout: PUBLISHED })
  expect((await official()).posts.x).toHaveLength(2)
})
