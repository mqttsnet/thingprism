import { addKeyAccount, newApp, newKey } from './keys'
import { chooseModel, dialog, expect, open, said, test } from './support'

const question = { messages: [{ role: 'user', content: '用一句话介绍自己' }] }

test('an application is connected, asks through the gateway and is counted', async ({ page, owner, standIns, playwright }) => {
  const key = newKey(standIns.ai, { models: ['gpt-e2e', 'gpt-e2e-mini'], text: '我是一个替身。' })
  await addKeyAccount(owner, '主力', key)
  await owner.api.call('PUT', `/workspaces/${owner.workspace}/gateway`, { enabled: true, scope: 'server' })
  await open(page, owner, 'gateway')

  await page.locator('.page-head').getByRole('button', { name: '连接应用' }).click()
  await dialog(page).getByRole('button', { name: 'Dify' }).click()
  await expect(dialog(page).getByText('它只用这一把，随时能断开')).toBeVisible()
  expect(await owner.api.get(`/workspaces/${owner.workspace}/gateway/apps`), 'looking makes no key').toEqual([])
  await dialog(page).getByRole('button', { name: '生成密钥' }).click()
  await expect(dialog(page).getByText('密钥只在这里显示这一次')).toBeVisible()
  const secret = (await dialog(page).locator('code').filter({ hasText: /^tpg_/ }).innerText()).trim()
  await expect(dialog(page).getByText('等它发来第一个请求')).toBeVisible()

  const app = await playwright.request.newContext({ baseURL: process.env.E2E_BASE_URL, extraHTTPHeaders: { authorization: `Bearer ${secret}` } })
  await test.step('OpenAI chat, as a stream', async () => {
    const answer = await app.post('/v1/chat/completions', { data: { model: 'gpt-e2e', stream: true, ...question } })
    expect(answer.status()).toBe(200)
    const text = (await answer.text())
      .split('\n')
      .filter((line) => line.startsWith('data: {'))
      .map((line) => (JSON.parse(line.slice(6)) as { choices: { delta?: { content?: string } }[] }).choices[0]?.delta?.content ?? '')
      .join('')
    expect(text).toBe('我是一个替身。')
  })
  await expect(dialog(page).getByText('连上了，已收到第一个请求')).toBeVisible({ timeout: 15_000 })
  await dialog(page).getByRole('button', { name: '完成' }).click()

  await test.step('Anthropic messages and OpenAI responses, translated for the same service', async () => {
    const messages = await app.post('/v1/messages', { data: { model: 'gpt-e2e', max_tokens: 100, ...question } })
    expect(messages.status()).toBe(200)
    expect(await messages.json()).toMatchObject({ role: 'assistant', content: [{ type: 'text', text: '我是一个替身。' }] })
    const responses = await app.post('/v1/responses', { data: { model: 'gpt-e2e', input: '在吗' } })
    expect(responses.status()).toBe(200)
    expect(JSON.stringify(await responses.json())).toContain('我是一个替身。')
    expect(standIns.ai.chats(key).map((c) => c.path)).toEqual(Array(3).fill('/v1/chat/completions'))
  })

  await test.step('what it may use, and what it may not', async () => {
    const models = (await (await app.get('/v1/models')).json()) as { data: { id: string }[] }
    expect(models.data.map((m) => m.id).sort()).toEqual(['gpt-e2e', 'gpt-e2e-mini'])
    const stranger = await playwright.request.newContext({ baseURL: process.env.E2E_BASE_URL, extraHTTPHeaders: { authorization: 'Bearer tpg_nobody' } })
    expect((await stranger.get('/v1/models')).status()).toBe(401)
    await stranger.dispose()
  })

  await test.step('three requests with 1,280 tokens each show in the gateway and in the usage', async () => {
    await page.getByRole('radio', { name: '请求记录' }).click()
    await expect(page.getByRole('row').filter({ hasText: 'gpt-e2e' })).toHaveCount(3)
    await open(page, owner, 'gateway')
    await expect(page.getByTestId('gateway-app').filter({ hasText: 'Dify' })).toContainText('3.8k')
    await open(page, owner, 'usage')
    await expect(page.getByText('3.8k').first()).toBeVisible()
    await expect(page.locator('main')).toContainText('主力')
  })

  await test.step('disconnected, its key stops working', async () => {
    await open(page, owner, 'gateway')
    await page.getByTestId('gateway-app').filter({ hasText: 'Dify' }).getByRole('button', { name: '断开' }).click()
    await expect.poll(async () => (await app.get('/v1/models')).status(), { timeout: 20_000 }).toBe(401)
  })
  await app.dispose()
})

test('when one key has reached its limit the next one answers, and the record says why', async ({ page, owner, standIns, playwright }) => {
  const plan = { models: ['gpt-e2e'], text: '第二把钥匙回答' }
  const empty = newKey(standIns.ai, { ...plan, refuse: { status: 429, code: 'rate_limit_exceeded', message: 'Rate limit reached', retryAfter: 600 } })
  const fresh = newKey(standIns.ai, plan)
  const first = await addKeyAccount(owner, '用完的', empty)
  const second = await addKeyAccount(owner, '有余量的', fresh)
  const pool = await owner.api.post<{ id: string }>(`/workspaces/${owner.workspace}/pools`, {
    name: '网关池',
    use: 'gateway',
    strategy: 'order',
    account_ids: [first.id, second.id],
  })
  const app = await playwright.request.newContext({
    baseURL: process.env.E2E_BASE_URL,
    extraHTTPHeaders: { authorization: `Bearer ${await newApp(owner, 'Dify', { pool_id: pool.id })}` },
  })

  const ask = async () => {
    const answer = await app.post('/v1/chat/completions', { data: { model: 'gpt-e2e', ...question } })
    expect(answer.status()).toBe(200)
    expect(JSON.stringify(await answer.json())).toContain('第二把钥匙回答')
  }
  await ask()
  expect(standIns.ai.chats(empty)).toHaveLength(1)
  // It rests now: the second request does not even try it.
  await ask()
  expect(standIns.ai.chats(empty)).toHaveLength(1)
  expect(standIns.ai.chats(fresh)).toHaveLength(2)

  await open(page, owner, 'gateway?tab=requests')
  const rows = page.getByRole('row').filter({ hasText: 'gpt-e2e' })
  await expect(rows).toHaveCount(2)
  // The older one went through both keys and says why, the newer one only through the second.
  await expect(rows.first().getByRole('img')).toHaveCount(1)
  await expect(rows.last().getByRole('img')).toHaveCount(2)
  await expect(rows.last().locator('[title*="请求太频繁"]')).toHaveCount(1)
  await expect(rows.last()).toContainText('用完的 没有回答，改由 有余量的 回答')
  await app.dispose()
})

test('an application stops at its monthly limit', async ({ page, owner, standIns, playwright }) => {
  await addKeyAccount(owner, '主力', newKey(standIns.ai, { models: ['gpt-e2e'] }))
  const app = await playwright.request.newContext({
    baseURL: process.env.E2E_BASE_URL,
    extraHTTPHeaders: { authorization: `Bearer ${await newApp(owner, '有上限的', { monthly_token_limit: 1_000 })}` },
  })
  const ask = () => app.post('/v1/chat/completions', { data: { model: 'gpt-e2e', ...question } })
  expect((await ask()).status()).toBe(200)
  await expect.poll(async () => (await ask()).status()).not.toBe(200)
  await open(page, owner, 'gateway?tab=requests')
  await expect(page.getByRole('row').filter({ hasText: '上限' }).first()).toBeVisible()
  await app.dispose()
})

test('a model can be turned off and get another name', async ({ page, owner, standIns, playwright }) => {
  const key = newKey(standIns.ai, { models: ['gpt-e2e', 'gpt-e2e-mini'] })
  await addKeyAccount(owner, '主力', key)
  const app = await playwright.request.newContext({
    baseURL: process.env.E2E_BASE_URL,
    extraHTTPHeaders: { authorization: `Bearer ${await newApp(owner, '应用')}` },
  })
  await open(page, owner, 'gateway?tab=models')
  await page.getByRole('switch', { name: 'gpt-e2e-mini' }).click()
  await expect.poll(async () => (await app.post('/v1/chat/completions', { data: { model: 'gpt-e2e-mini', ...question } })).ok()).toBe(false)

  await page.getByRole('button', { name: '起个别名' }).click()
  await dialog(page).getByLabel('别名').fill('fast')
  await chooseModel(page, '对应的模型', 'gpt-e2e')
  await dialog(page).getByRole('button', { name: /添加|保存/ }).click()
  await said(page, '已添加，应用里填这个名字就行')
  const answer = await app.post('/v1/chat/completions', { data: { model: 'fast', ...question } })
  expect(answer.status()).toBe(200)
  expect(standIns.ai.chats(key).at(-1)!.model).toBe('gpt-e2e')
  await app.dispose()
})
