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

  await test.step('reading all news does not settle it', async () => {
    await page.getByTestId('notifications-read-all').click()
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
