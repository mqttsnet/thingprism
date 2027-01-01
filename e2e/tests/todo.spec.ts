import { addKeyAccount, EXITS, newKey, newProxyUser } from './keys'
import { expect, open, test } from './support'

test('what waits for me stands in the bell, with the button that settles it', async ({ page, owner, standIns }) => {
  const plan = { models: ['gpt-e2e'] }
  const key = newKey(standIns.ai, plan)
  const account = await addKeyAccount(owner, '会失效的', key)
  const refresh = () => owner.api.post(`/workspaces/${owner.workspace}/accounts/${account.id}/refresh`)
  await open(page, owner, 'accounts')
  await expect(page.getByTestId('account-item')).toContainText('正常')
  await expect(page.getByTestId('todo-count')).toHaveCount(0)

  // The page stays open all the time: everything below arrives by itself.
  standIns.ai.revoke(key)
  await refresh()
  await expect(page.getByTestId('todo-count')).toHaveText('1', { timeout: 20_000 })
  await page.getByTestId('notification-bell').click()
  const entry = page.getByTestId('todo-item')
  await expect(entry).toHaveCount(1)
  await expect(entry).toHaveAttribute('data-kind', 'sign_in')
  await expect(entry).toContainText('会失效的')

  await test.step('it cannot be swept away: it comes back, and is still counted', async () => {
    const box = (await entry.boundingBox())!
    await page.mouse.move(box.x + 60, box.y + 14)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width - 10, box.y + 16, { steps: 6 })
    await page.mouse.up()
    await expect(entry).toBeVisible()
    await expect(page.getByTestId('todo-count')).toHaveText('1')
  })

  await entry.getByRole('button').click()
  const form = page.getByRole('dialog', { name: '重新登录「会失效的」' })
  await expect(form).toBeVisible()
  await form.getByRole('button', { name: '关闭' }).click()

  standIns.ai.key(key, plan)
  await refresh()
  await expect(page.getByTestId('todo-count')).toHaveCount(0, { timeout: 20_000 })
  await expect(page.getByTestId('account-item')).toContainText('正常')
})

test('a proxy that is down waits for me only when an account uses it', async ({ page, owner, standIns }) => {
  const account = await addKeyAccount(owner, '走代理的', newKey(standIns.ai, { models: ['gpt-e2e'] }))
  const used = newProxyUser(standIns.proxy, EXITS.tokyo)
  const ws = `/workspaces/${owner.workspace}`
  standIns.proxy.setDown(used.user, true)
  // One that never worked is down at once.
  const { id } = await owner.api.post<{ id: string }>(`${ws}/proxies`, { name: '东京一号', address: used.address })
  const state = async () => (await owner.api.get<{ state: string }>(`${ws}/proxies/${id}`)).state
  await expect.poll(state, { timeout: 20_000 }).toBe('down')
  // The page has read its lists and does not listen yet: what changes now is not missed.
  await page.route(/\/live(\?|$)/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1_500))
    await route.continue()
  })
  await open(page, owner, 'overview')
  await expect(page.getByTestId('notification-bell')).toBeVisible()
  await expect(page.getByTestId('todo-count')).toHaveCount(0)

  await owner.api.call('PATCH', `${ws}/accounts/${account.id}`, { proxy_id: id })
  await expect(page.getByTestId('todo-count')).toHaveText('1', { timeout: 20_000 })
  await page.getByTestId('notification-bell').click()
  const entry = page.getByTestId('todo-item')
  await expect(entry).toHaveAttribute('data-kind', 'proxy')
  await entry.getByRole('button').click()
  await expect(page).toHaveURL(new RegExp(`/proxies\\?id=${id}`))

  standIns.proxy.setDown(used.user, false)
  await owner.api.post(`${ws}/proxies/check`, { ids: [id] })
  await expect(page.getByTestId('todo-count')).toHaveCount(0, { timeout: 20_000 })
})

test('a card on the screen does not cover the bell', async ({ page, owner, standIns }) => {
  // The other tests put a card away before it is in their way; this one is about the card.
  await page.removeLocatorHandler(page.getByRole('alertdialog'))
  const key = newKey(standIns.ai, { models: ['gpt-e2e'] })
  const account = await addKeyAccount(owner, '会失效的', key)
  await open(page, owner, 'accounts')
  await expect(page.getByTestId('account-item')).toContainText('正常')
  standIns.ai.revoke(key)
  await owner.api.post(`/workspaces/${owner.workspace}/accounts/${account.id}/refresh`)
  const card = page.getByRole('alertdialog').filter({ hasText: '会失效的' })
  await expect(card).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('notification-bell').click()
  await expect(card).toHaveCount(0)
  await page.getByTestId('todo-item').getByRole('button').click()
  await expect(page.getByRole('dialog', { name: '重新登录「会失效的」' })).toBeVisible()
})

test('what has happened is put away by hand and by the keyboard, and all at once with a way back', async ({ page, owner, standIns }) => {
  const ws = `/workspaces/${owner.workspace}`
  // Three keys that stop working and work again: settled, so their notices are news.
  for (const name of ['甲', '乙', '丙']) {
    const key = newKey(standIns.ai, { models: ['gpt-e2e'] })
    const account = await addKeyAccount(owner, name, key)
    standIns.ai.revoke(key)
    await owner.api.post(`${ws}/accounts/${account.id}/refresh`)
    standIns.ai.key(key, { models: ['gpt-e2e'] })
    await owner.api.post(`${ws}/accounts/${account.id}/refresh`)
  }
  const told = async () => (await owner.api.get<{ items: { read: boolean }[] }>(`${ws}/notifications`)).items
  await expect.poll(async () => (await told()).length, { timeout: 20_000 }).toBe(3)
  await open(page, owner, 'overview')
  await page.getByTestId('notification-bell').click()
  const cards = page.getByTestId('notification-item')
  await expect(cards).toHaveCount(1)
  await expect.poll(async () => (await told()).every((one) => one.read), { message: 'what was on the screen was seen' }).toBe(true)
  await page.getByTestId('notification-more').click()
  await expect(cards).toHaveCount(3)

  const box = (await cards.first().boundingBox())!
  await page.mouse.move(box.x + 60, box.y + 14)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width - 10, box.y + 16, { steps: 6 })
  await page.mouse.up()
  await expect(cards).toHaveCount(2)
  await expect.poll(async () => (await told()).length).toBe(2)

  await cards.first().getByRole('button').first().focus()
  await page.keyboard.press('Delete')
  await expect(cards).toHaveCount(1)
  await expect(cards.first().getByRole('button').first(), 'the keyboard goes on with the next one').toBeFocused()

  await page.getByTestId('notifications-clear').click()
  await expect(page.getByTestId('notifications-none')).toBeVisible()
  await page.getByRole('button', { name: '撤销' }).click()
  await expect(cards).toHaveCount(1)
  expect(await told()).toHaveLength(1)
})
