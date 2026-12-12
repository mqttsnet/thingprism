import { expect, test, type Page } from '@playwright/test'

import { MockServices } from './mock-services'
import { MOCK_PLATFORMS, nav, openWorkspace } from './support'

/**
 * 平台数据 in 复盘. The Bluesky post from zzzzz-overseas is read through Bluesky's public API (the
 * stand-in in tools/mock-platforms/official.py) when a member asks for it; the two 小红书 posts from
 * zz-publishing get their numbers from a table a member pastes, one row found by its link and one
 * found only by its title, which the member assigns. Every number is labelled with where it came
 * from; metrics nobody provided stay 未接入. A weekly review run by the AI (a scripted model) reads
 * the numbers with their sample sizes.
 *
 * Named to run last: it uses the posts the earlier files published and publishes nothing itself, so
 * their @persisted counts hold.
 */

const XHS_TITLE = '樱花季出游'
const XHS_ACCOUNT = '樱花主号'
const BSKY_ACCOUNT = 'Bluesky 旅行号'
const BSKY_TITLE = '京都赏樱三日'

const mock = new MockServices()
test.beforeAll(async () => {
  await mock.start()
})
test.afterAll(async () => {
  await mock.stop()
})

interface Job {
  id: string
  account_name: string
  platform: string
  status: string
  finished_at: string | null
  receipt_url: string | null
}

interface JobMetrics {
  latest: { metric: string; value: number; source: string }[]
}

async function get<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(path)
  expect(response.ok(), `GET ${path}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

async function published(page: Page, workspaceId: string, platform: string): Promise<Job[]> {
  const { items } = await get<{ items: Job[] }>(page, `/api/workspaces/${workspaceId}/publish/jobs?platform=${platform}&status=succeeded`)
  return items
}

const metric = (page: Page, scope: string, key: string) => page.getByTestId(scope).and(page.locator(`[data-metric=${key}]`))
const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

test('@fresh platform numbers come from the official API, an imported table and nowhere else', async ({ page }) => {
  test.setTimeout(150_000)
  const workspaceId = await openWorkspace(page)
  const base = `/api/workspaces/${workspaceId}`
  const [bluesky] = (await published(page, workspaceId, 'bluesky')).filter((j) => j.account_name === BSKY_ACCOUNT)
  const xhs = (await published(page, workspaceId, 'xiaohongshu')).filter((j) => j.account_name === XHS_ACCOUNT)
  expect(bluesky).toBeTruthy()
  expect(xhs).toHaveLength(2)
  // zz-publishing: the first post's receipt is the platform's 发布成功 page; the second was recorded
  // by a member with the note manager's link. Neither link names the post, as is common at home.
  const linked = xhs.find((j) => j.receipt_url?.endsWith('/new/note-manager'))!
  const unlinked = xhs.find((j) => j.id !== linked?.id)!
  expect(linked).toBeTruthy()

  await test.step('before anything is read, 复盘 says 未接入 instead of a number', async () => {
    await nav(page, '复盘')
    await expect(page.getByTestId('insight-metric')).toHaveCount(5)
    await expect(page.getByTestId('insight-metrics').getByTestId('metric-missing')).toHaveCount(5)
  })

  await test.step('a Bluesky post is read through the official API on request', async () => {
    const response = await fetch(`${MOCK_PLATFORMS}/_mock/official/stats`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ platform: 'bluesky', stats: { likeCount: 21, replyCount: 4, repostCount: 2, quoteCount: 1, bookmarkCount: 5 } }),
    })
    expect(response.ok).toBe(true)

    await page.goto(`/w/${workspaceId}/publish?job=${bluesky!.id}`)
    const panel = page.getByTestId('job-metrics')
    await expect(panel).toContainText('官方接口提供点赞、评论、分享、收藏')
    await expect(metric(page, 'job-metric', 'likes')).toContainText('未接入')
    await panel.getByTestId('job-metrics-refresh').click()
    await expect(page.locator('.n-message').filter({ hasText: '已从平台更新' })).toBeVisible()
    await expect(metric(page, 'job-metric', 'likes')).toContainText('21')
    await expect(metric(page, 'job-metric', 'likes').getByTestId('job-metric-source')).toHaveText('官方接口 · 刚刚')
    await expect(metric(page, 'job-metric', 'shares')).toContainText('3') // reposts and quotes
    // Bluesky gives no view counts: nothing is made up.
    await expect(metric(page, 'job-metric', 'views')).toContainText('未接入')
    await page.keyboard.press('Escape')
  })

  await test.step('a table from the 小红书 creator center is matched by link, and a title-only row waits for a person', async () => {
    await nav(page, '复盘')
    await page.getByTestId('metric-import-open').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '导入平台数据' })
    const table = [
      ['笔记链接', '平台', '笔记标题', '阅读量', '点赞', '评论', '收藏', '统计时间'],
      [linked.receipt_url!, '小红书', XHS_TITLE, '320', '18', '2', '6', today()],
      ['', '小红书', XHS_TITLE, '150', '9', '1', '3', today()],
      ['https://www.xiaohongshu.com/explore/0000000000000000deadbeef', '小红书', '别人的笔记', '99', '9', '', '', today()],
    ]
    await dialog.getByTestId('metric-import-text').locator('textarea').fill(table.map((r) => r.join('\t')).join('\n'))
    await dialog.getByTestId('metric-import-check').click()

    const row = (line: number) => dialog.locator(`[data-testid=metric-import-row][data-line="${line}"]`)
    await expect(row(2).getByTestId('metric-import-status')).toHaveText('可以导入')
    await expect(row(3).getByTestId('metric-import-status')).toHaveText('请选择')
    await expect(row(4).getByTestId('metric-import-status')).toHaveText('找不到')
    await expect(dialog.getByTestId('metric-import-save')).toHaveText('导入 1 行')

    // Both posts have this title: the member picks the other one (the older one, listed last).
    await row(3).getByTestId('metric-import-choose').click()
    const options = page.locator('.n-base-select-option')
    await expect(options).toHaveCount(2)
    await options.last().click()
    await expect(dialog.getByTestId('metric-import-save')).toHaveText('导入 2 行')
    await dialog.getByTestId('metric-import-save').click()
    await expect(dialog.getByTestId('metric-import-done')).toContainText('已导入 2 条帖子的 8 个数字')
    await dialog.getByRole('button', { name: '完成' }).click()

    const values = async (id: string) =>
      Object.fromEntries((await get<JobMetrics>(page, `${base}/publish/jobs/${id}/metrics`)).latest.map((p) => [p.metric, [p.value, p.source]]))
    expect(await values(linked.id)).toEqual({ views: [320, 'import'], likes: [18, 'import'], comments: [2, 'import'], saves: [6, 'import'] })
    expect(await values(unlinked.id)).toEqual({ views: [150, 'import'], likes: [9, 'import'], comments: [1, 'import'], saves: [3, 'import'] })
  })

  await test.step('importing the same table again records nothing twice', async () => {
    await page.getByTestId('metric-import-open').click()
    const dialog = page.locator('.n-modal').filter({ hasText: '导入平台数据' })
    await dialog
      .getByTestId('metric-import-text')
      .locator('textarea')
      .fill(['笔记链接\t阅读量\t点赞\t评论\t收藏\t统计时间', `${linked.receipt_url}\t320\t18\t2\t6\t${today()}`].join('\n'))
    await dialog.getByTestId('metric-import-check').click()
    await expect(dialog.locator('[data-testid=metric-import-row][data-line="2"]').getByTestId('metric-import-status')).toHaveText('导入过')
    await expect(dialog.getByTestId('metric-import-save')).toBeDisabled()
    await page.keyboard.press('Escape')
  })

  await test.step('复盘 sums each metric with its sample size and sources; the work shows each account', async () => {
    await page.reload()
    const likes = metric(page, 'insight-metric', 'likes')
    await expect(likes.getByTestId('metric-value')).toHaveText('48') // 21 + 18 + 9
    await expect(likes).toContainText(/3\/\d+ 条 · 官方接口、导入 · \d{2}-\d{2}/)
    await expect(metric(page, 'insight-metric', 'views').getByTestId('metric-value')).toHaveText('470')
    await expect(metric(page, 'insight-metric', 'views')).toContainText(/2\/\d+ 条 · 导入/)

    const work = page.getByTestId('insight-work').filter({ hasText: XHS_TITLE })
    await expect(work.locator('[data-metric=likes]')).toHaveText('27')
    await work.getByTestId('insight-work-toggle').click()
    const breakdown = page.getByTestId('work-metrics')
    await expect(breakdown.getByTestId('work-metrics-variant')).toContainText('小红书平台稿')
    await expect(breakdown.getByTestId('work-metrics-post')).toHaveCount(2)
    await expect(breakdown.getByTestId('work-metrics-post').first()).toContainText(XHS_ACCOUNT)
    await expect(breakdown.getByTestId('work-metrics-post').first().getByTestId('metric-source').first()).toHaveText(/^导入 · \d{2}-\d{2}$/)

    const sky = page.getByTestId('insight-work').filter({ hasText: BSKY_TITLE })
    await expect(sky.locator('[data-metric=likes]')).toHaveText('21')
    await expect(sky.locator('[data-metric=views]')).toHaveText('未接入')
    await expect(page.getByTestId('insight-account').filter({ hasText: XHS_ACCOUNT }).locator('[data-metric=views]')).toHaveText('470')
  })

  await test.step('the weekly review reads the numbers with sample sizes and cites them', async () => {
    const report = `小红书 · ${XHS_ACCOUNT}：点赞合计 27（n=2，来源：导入）；Bluesky 点赞 21（n=1，来源：官方接口）。样本少于 3 条，不做比较。`
    mock.reply(
      { text: '先看发布结果和平台数据。', calls: [{ name: 'post_metrics', arguments: { days: 7 } }] },
      { text: '', calls: [{ name: 'save_note', arguments: { title: `周复盘 ${today()}`, text: report } }] },
      report,
    )
    await page.goto(`/w/${workspaceId}/agent`)
    const weekly = page.getByTestId('agent-template').filter({ hasText: '周复盘' })
    await weekly.click()
    await expect(page.getByTestId('agent-goal').locator('textarea')).toHaveValue(/post_metrics/)
    await page.getByTestId('agent-start').click()
    await expect(page).toHaveURL(/\/agent\/[0-9a-f-]{36}$/)
    await expect(page.getByTestId('agent-status')).toHaveAttribute('data-status', 'done', { timeout: 30_000 })
    await expect(page.getByTestId('agent-result')).toContainText(report)

    // The model was given each post's values with their source, and the groups with n, total and median.
    const prompt = mock.lastPrompt()
    expect(prompt).toContain('样本量')
    expect(prompt).toContain(`小红书 · ${XHS_ACCOUNT}`)
    expect(prompt).toContain('n=2，合计 27，中位数 13.5')
    expect(prompt).toContain('（导入 · ')
    expect(prompt).toContain('（官方接口 · ')
    expect(prompt).toContain('不能说明因果')

    const notes = await get<{ items: { title: string }[] }>(page, `${base}/sources`)
    expect(notes.items.map((n) => n.title)).toContain(`周复盘 ${today()}`)
  })
})

test('@persisted after a rebuild the numbers and their sources are still there', async ({ page }) => {
  await openWorkspace(page)
  await nav(page, '复盘')
  const likes = metric(page, 'insight-metric', 'likes')
  await expect(likes.getByTestId('metric-value')).toHaveText('48')
  await expect(likes).toContainText('官方接口、导入')
})
