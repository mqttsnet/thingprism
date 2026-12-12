import { type APIRequestContext, type Page } from '@playwright/test'

import { MockServices } from './mock-services'
import { createFromMenu, expect, nav, openWorkspace, test } from './support'

/**
 * AI 任务 and MCP. A member asks for a post; the agent (a scripted model calling ThingPrism's tools)
 * looks around, stops before publishing until the member approves, and is told to cancel it in a
 * follow-up, which waits for approval again. A schedule runs on demand. An AI client connects over
 * MCP with a read-only personal access token, sees only the read tools, and loses access when the
 * token is revoked.
 *
 * Named to run last: it uses the 小红书 account and version from zz-publishing.spec.ts and the
 * model services from writing-assistant.spec.ts. The post is scheduled for later and cancelled, so
 * the stand-in platform gets nothing (zz-publishing's @persisted test counts its posts).
 */

const ACCOUNT = '樱花主号'
const TITLE = '樱花季出游'

const mock = new MockServices()
test.beforeAll(async () => {
  await mock.start()
})
test.afterAll(async () => {
  await mock.stop()
})

async function get<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(path)
  expect(response.ok(), `GET ${path}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

const steps = (page: Page) => page.getByTestId('agent-step')
const status = (page: Page) => page.getByTestId('agent-status')
const approval = (page: Page) => page.getByTestId('agent-approval')

interface Job {
  id: string
  status: string
}

interface Task {
  steps: { tool: string | null; output: { jobs?: Job[]; job?: Job } | null }[]
}

test('@fresh an AI task asks before it publishes, and a follow-up cancels the post after another approval', async ({ page }) => {
  test.setTimeout(120_000)
  const workspaceId = await openWorkspace(page)
  const base = `/api/workspaces/${workspaceId}`
  const variant = (
    await get<{ items: { document_id: string; work_title: string }[] }>(
      page,
      `${base}/variants?platform=xiaohongshu&q=${encodeURIComponent(TITLE)}`,
    )
  ).items.find((v) => v.work_title === TITLE)!
  const account = (await get<{ id: string; name: string }[]>(page, `${base}/accounts?platform=xiaohongshu`)).find(
    (a) => a.name === ACCOUNT,
  )!
  const later = new Date(Date.now() + 2 * 86_400_000).toISOString()
  let taskUrl = ''

  await test.step('the AI looks around with read tools, then stops before publishing', async () => {
    mock.reply(
      {
        text: '我先看看工作区和这篇平台稿。',
        calls: [
          { name: 'workspace_overview', arguments: {} },
          { name: 'get_variant', arguments: { variant_id: variant.document_id } },
        ],
      },
      {
        text: '平台稿没有问题，账号登录正常。',
        calls: [{ name: 'publish', arguments: { variant_id: variant.document_id, account_ids: [account.id], start_at: later } }],
      },
      { text: `已安排「${TITLE}」后天发到${ACCOUNT}。[查看发布队列](/w/${workspaceId}/publish)` },
    )
    await createFromMenu(page, '新建 AI 任务')
    await expect(page).toHaveURL(/\/agent\?new=/)
    await page.getByTestId('agent-goal').locator('textarea').fill(`把「${TITLE}」安排到后天发${ACCOUNT}`)
    await page.getByTestId('agent-start').click()
    await expect(page).toHaveURL(/\/agent\/[0-9a-f-]{36}$/)
    taskUrl = new URL(page.url()).pathname

    await expect(approval(page)).toBeVisible({ timeout: 30_000 })
    await expect(approval(page)).toContainText('发布：等你确认')
    // Semi-automatic unless the model asks otherwise: the post is filled in and waits for the member.
    await expect(approval(page)).toContainText(`「${TITLE}」（小红书）填进 ${ACCOUNT} 的发布页`)
    await expect(approval(page)).toContainText('停在发布前等你点发布')
    await expect(status(page)).toHaveAttribute('data-status', 'waiting')
    await expect(steps(page).and(page.locator('[data-kind=tool][data-status=done]'))).toHaveCount(2)

    // The model was offered the tools and saw what they returned; it waits with the task.
    expect(mock.generations()).toHaveLength(2)
    expect(mock.generations()[0]!.tools).toEqual(expect.arrayContaining(['workspace_overview', 'publish', 'cancel_publish']))
    expect(mock.lastPrompt()).toContain(TITLE)
    expect(mock.lastPrompt()).toContain(`把「${TITLE}」安排到后天发${ACCOUNT}`)
  })

  await test.step('the workbench says something waits, and approving lets the task finish', async () => {
    await nav(page, '工作台')
    const item = page.getByTestId('attention-item').filter({ hasText: '1 个 AI 操作等你确认' })
    await expect(item).toBeVisible()
    await item.getByRole('button', { name: '去确认' }).click()
    await expect(page).toHaveURL(/\/agent\?status=waiting$/)
    await page.locator('[data-testid=agent-task-row][data-status=waiting]').first().click()
    await expect(page).toHaveURL(new RegExp(`${taskUrl}$`))

    await page.getByTestId('agent-approve').click()
    await expect(status(page)).toHaveAttribute('data-status', 'done', { timeout: 30_000 })
    await expect(page.getByTestId('agent-result')).toContainText(`已安排「${TITLE}」后天发到${ACCOUNT}`)
    expect(mock.generations()).toHaveLength(3)
    await expect(page.getByTestId('agent-usage')).toHaveText('模型请求 3 次 · 3.6k → 240 token')

    // The report's link opens the queue in the app, where the post waits for its time.
    await page.getByTestId('agent-result').getByRole('link', { name: '查看发布队列' }).click()
    await expect(page).toHaveURL(new RegExp(`/w/${workspaceId}/publish$`))
    const task = await get<Task>(page, `${base}/agent/tasks/${taskUrl.split('/').at(-1)}`)
    const job = task.steps.find((s) => s.tool === 'publish')!.output!.jobs![0]!
    expect((await get<Job>(page, `${base}/publish/jobs/${job.id}`)).status).toBe('scheduled')

    await page.goBack()
    await expect(page).toHaveURL(new RegExp(`${taskUrl}$`))
    mock.reply({ text: '', calls: [{ name: 'cancel_publish', arguments: { job_id: job.id } }] }, { text: '已取消，这条不会发出。' })
  })

  await test.step('a follow-up continues the same task and its cancel waits for approval too', async () => {
    await page.getByTestId('agent-follow-up').locator('textarea').fill('先别发了，取消它')
    await page.getByTestId('agent-follow-send').click()
    await expect(approval(page)).toContainText('取消发布：等你确认', { timeout: 30_000 })
    await page.getByTestId('agent-approve').click()
    await expect(status(page)).toHaveAttribute('data-status', 'done', { timeout: 30_000 })
    await expect(page.getByTestId('agent-result').last()).toContainText('已取消，这条不会发出。')

    // The model saw the whole conversation, the first round's results included.
    expect(mock.lastPrompt()).toContain('先别发了，取消它')
    expect(mock.lastPrompt()).toContain(`把「${TITLE}」安排到后天发${ACCOUNT}`)
    const task = await get<Task>(page, `${base}/agent/tasks/${taskUrl.split('/').at(-1)}`)
    const job = task.steps.find((s) => s.tool === 'publish')!.output!.jobs![0]!
    expect((await get<Job>(page, `${base}/publish/jobs/${job.id}`)).status).toBe('cancelled')
  })
})

test('@fresh a schedule runs on demand like any other task', async ({ page }) => {
  await openWorkspace(page)
  await nav(page, '定时任务')

  await test.step('a schedule starts from the daily check template', async () => {
    await page.getByTestId('schedule-new').click()
    const form = page.getByTestId('schedule-form')
    await expect(form.getByTestId('schedule-name').locator('input')).toHaveValue('每日巡检')
    await expect(form.getByTestId('schedule-goal').locator('textarea')).toHaveValue(/登录/)
    await form.getByTestId('schedule-save').click()
    await expect(page.getByTestId('schedule-row').filter({ hasText: '每日巡检' })).toContainText('每天 09:00')
  })

  await test.step('running it now opens a task that reports back', async () => {
    mock.reply('账号都正常，没有失败的发布。')
    await page.getByTestId('schedule-row').filter({ hasText: '每日巡检' }).getByTestId('schedule-run').click()
    await expect(page).toHaveURL(/\/agent\/[0-9a-f-]{36}$/)
    await expect(status(page)).toHaveAttribute('data-status', 'done', { timeout: 30_000 })
    await expect(page.getByText('定时：每日巡检')).toBeVisible()
    await expect(page.getByTestId('agent-result')).toContainText('账号都正常')
    await nav(page, '定时任务')
    await expect(page.getByTestId('schedule-row').filter({ hasText: '每日巡检' })).toContainText('上次：已完成')
  })
})

async function rpc(request: APIRequestContext, path: string, token: string, method: string, params: object = {}) {
  return request.post(path, {
    headers: { authorization: `Bearer ${token}`, accept: 'application/json, text/event-stream' },
    data: { jsonrpc: '2.0', id: 1, method, params },
  })
}

test('@fresh an AI client connects over MCP with a read-only token until it is revoked', async ({ page, request }) => {
  await openWorkspace(page)
  await nav(page, '设置')
  await page.getByRole('menuitem', { name: 'MCP 与令牌', exact: true }).click()
  await expect(page.getByTestId('mcp-endpoint')).toContainText('/mcp')
  const path = new URL((await page.getByTestId('mcp-endpoint').textContent())!).pathname
  let token = ''

  await test.step('a read-only token is shown once, with settings for the clients', async () => {
    await page.getByTestId('token-name').locator('input').fill('E2E 客户端')
    await page.getByTestId('token-create').click()
    const created = page.getByTestId('token-created')
    token = (await created.getByTestId('token-value').textContent())!.trim()
    expect(token).toMatch(/^tpk_/)
    await expect(created.locator('pre')).toContainText(`claude mcp add --transport http thingprism`)
    await expect(created.locator('pre')).toContainText(token)
    await created.getByRole('button', { name: '我已保存' }).click()
    await expect(page.getByTestId('token-row').filter({ hasText: 'E2E 客户端' })).toContainText('只读')
    await expect(page.getByText(token)).toHaveCount(0)
  })

  await test.step('the client sees only the read tools and can use them', async () => {
    const init = await rpc(request, path, token, 'initialize', {
      protocolVersion: '2025-06-18',
      capabilities: {},
      clientInfo: { name: 'e2e', version: '1' },
    })
    expect(init.status()).toBe(200)
    expect((await init.json()).result.serverInfo).toMatchObject({ name: 'thingprism', title: 'ThingPrism' })

    const listed = (await (await rpc(request, path, token, 'tools/list')).json()).result.tools as { name: string }[]
    const names = listed.map((t) => t.name)
    expect(names).toEqual(expect.arrayContaining(['workspace_overview', 'list_works', 'list_accounts']))
    expect(names).not.toContain('create_work')
    expect(names).not.toContain('publish')

    const called = await (await rpc(request, path, token, 'tools/call', { name: 'list_works', arguments: { query: TITLE } })).json()
    expect(called.result.isError).toBe(false)
    expect(called.result.content[0].text).toContain(TITLE)

    const refused = await (await rpc(request, path, token, 'tools/call', { name: 'publish', arguments: {} })).json()
    expect(refused.error ?? refused.result?.isError).toBeTruthy()
  })

  await test.step('the token shows when it was used, and revoking it locks the client out', async () => {
    await page.reload()
    const row = page.getByTestId('token-row').filter({ hasText: 'E2E 客户端' })
    await expect(row).toContainText('使用过')
    await row.getByTestId('token-revoke').click()
    await page.locator('.n-dialog').getByRole('button', { name: '撤销' }).click()
    await expect(row).toHaveAttribute('data-active', 'false')
    expect((await rpc(request, path, token, 'tools/list')).status()).toBe(401)
  })
})

test('@persisted AI tasks and schedules survive a container rebuild', async ({ page }) => {
  await openWorkspace(page)
  await nav(page, '全部任务')
  // Only this file's tasks: zzzzzz-metrics runs a weekly review (复盘最近 7 天…) of its own.
  const done = page.locator('[data-testid=agent-task-row][data-status=done]').filter({ hasNotText: '复盘最近 7 天' })
  await expect(done).toHaveCount(2)
  await nav(page, '定时任务')
  await expect(page.getByTestId('schedule-row').filter({ hasText: '每日巡检' })).toContainText('上次：已完成')
})
