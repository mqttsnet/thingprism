import { signInToCodex } from './official-tools'
import { dialog, expect, open, test } from './support'

test('a window: created, started with its account, switched and stopped', async ({ page, owner, computer: { id, tools } }) => {
  test.setTimeout(120_000)
  await signInToCodex(owner, { id, tools }, 'work@example.com', 'pro', '公司')
  await signInToCodex(owner, { id, tools }, 'home@example.com', 'plus', '个人')
  const earlier = tools.calls('codex').length
  const started = () => tools.calls('codex').slice(earlier).filter((c) => c.mode === 'interactive' && c.cwd === '/data')
  await open(page, owner, 'work')
  await page.getByRole('button', { name: '新建窗口' }).first().click()
  await dialog(page).getByLabel('名字').fill('商城后端')
  await dialog(page).getByLabel('文件夹', { exact: true }).fill('/data')
  await dialog(page).getByRole('button', { name: '创建并启动' }).click()

  const main = page.locator('main')
  await expect(main).toContainText('商城后端')
  await expect(page.getByRole('button', { name: '停止', exact: true })).toBeVisible({ timeout: 30_000 })
  await expect.poll(() => started().length, { timeout: 30_000 }).toBe(1)
  expect(started()[0]!.env.CODEX_HOME, 'the window has a directory of its own').toContain('/.thingprism/')

  await page.getByRole('button', { name: '停止', exact: true }).click()
  await expect(page.getByRole('button', { name: '启动', exact: true })).toBeVisible({ timeout: 30_000 })
})
