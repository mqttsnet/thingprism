import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import { mock, nav, openWorkspace } from './support'

/**
 * Working with many accounts and proxies at once: the account list with filters kept in the link,
 * one change applied to several selected accounts, and a pasted list of proxies that is saved,
 * checked and cleaned up.
 *
 * Then logins checked in the background, by hand and for several accounts, and the account drawer
 * with its timeline; and accounts added from a pasted table and from the filled-in template, and
 * exported for a spreadsheet.
 *
 * Named to run after zz-publishing.spec.ts, whose publish dialog expects the only 小红书 account;
 * the accounts made here are on other platforms and are deleted again at the end. The login checks
 * use that 小红书 account and leave it signed in, as its @persisted test expects.
 */

const ACCOUNTS: [string, string, string[]][] = [
  ['douyin', '批量·美食号', ['美食']],
  ['douyin', '批量·探店号', ['美食', '探店']],
  ['kuaishou', '批量·家居号', ['家居']],
]

async function api<T>(page: Page, method: 'GET' | 'POST', path: string, data?: unknown): Promise<T> {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'tp_csrf')?.value ?? ''
  const response = await page.request.fetch(path, { method, headers: { 'X-CSRF-Token': csrf }, data: data as never })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

const rows = (page: Page) => page.getByTestId('account-row')
const row = (page: Page, name: string) => page.locator(`[data-testid=account-row][data-account="${name}"]`)

test('@fresh accounts are filtered, changed together and proxies are pasted in bulk', async ({ page }) => {
  test.setTimeout(120_000)
  const workspaceId = await openWorkspace(page)
  for (const [platform, name, tags] of ACCOUNTS) {
    await api(page, 'POST', `/api/workspaces/${workspaceId}/accounts`, { platform, name, tags })
  }

  await test.step('the list view shows the accounts a search finds, and the search is in the link', async () => {
    await nav(page, '平台账号')
    await page.getByTestId('view-list').click()
    await page.getByTestId('account-search').locator('input').fill('批量')
    await expect(rows(page)).toHaveCount(3)
    await expect(page).toHaveURL(/[?&]q=%E6%89%B9%E9%87%8F/)
  })

  await test.step('a tag is added to two selected accounts at once', async () => {
    for (const name of ['批量·美食号', '批量·探店号']) await row(page, name).locator('.n-checkbox').click()
    const bar = page.getByTestId('batch-bar')
    await expect(bar).toContainText('已选 2 个')
    await bar.getByRole('button', { name: '标签' }).click()
    const dialog = page.getByTestId('batch-dialog')
    await dialog.locator('.n-select').click()
    await page.keyboard.type('重点')
    await page.keyboard.press('Enter')
    // Esc closes only the tag menu, which can open over the dialog; the dialog stays.
    await page.keyboard.press('Escape')
    await expect(page.locator('.n-base-select-menu:visible')).toHaveCount(0)
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: '应用到 2 个账号' }).click()
    await expect(page.locator('.n-message').filter({ hasText: '已修改 2 个账号' })).toBeVisible()
    await expect(bar).toHaveCount(0)
    await expect(row(page, '批量·美食号')).toContainText('重点')
    await expect(row(page, '批量·家居号')).not.toContainText('重点')
  })

  await test.step('a link with filters opens the same list, and the view is remembered', async () => {
    await page.goto(`/w/${workspaceId}/accounts?tag=${encodeURIComponent('重点')}`)
    await expect(rows(page)).toHaveCount(2)
    await expect(page.locator('.filters')).toContainText('2 / ')
    await page.getByRole('button', { name: '清除筛选' }).first().click()
    await expect(page).not.toHaveURL(/tag=/)
  })

  await test.step('the selected accounts are deleted together', async () => {
    await page.getByTestId('account-search').locator('input').fill('批量')
    await expect(rows(page)).toHaveCount(3)
    await page.locator('.accounts thead .n-checkbox').click()
    await expect(page.getByTestId('batch-bar')).toContainText('已选 3 个')
    await page.getByTestId('batch-bar').getByRole('button', { name: '删除' }).click()
    await page.locator('.n-dialog').getByRole('button', { name: '删除' }).click()
    await expect(page.locator('.n-message').filter({ hasText: '已删除 3 个账号' })).toBeVisible()
    await expect(page.getByText('没有符合条件的账号')).toBeVisible()
  })

  await test.step('a pasted list of proxies is read, saved, checked, and the dead ones removed', async () => {
    await nav(page, '代理')
    await page.getByTestId('import-proxies').click()
    await page
      .getByTestId('proxy-import-text')
      .locator('textarea')
      .fill(['# 测试用的代理', 'http://mock-platforms:9100', 'mock-platforms:9100', 'socks5://u:p@mock-platforms:1080', 'mock-platforms:9'].join('\n'))
    const preview = page.getByTestId('proxy-import-preview')
    await expect(preview.locator('tbody tr')).toHaveCount(4)
    await expect(preview).toContainText('和前面的行重复')
    await page.getByTestId('proxy-import-save').click()

    // The SOCKS5 proxy wants a username and password: the check signs in and sees the same exit.
    const results = page.getByTestId('proxy-import-results')
    await expect(results.locator('tbody tr')).toHaveCount(3)
    await expect(results.locator('tbody tr').filter({ hasText: 'mock-platforms:1080' })).toContainText('203.0.113.', { timeout: 30_000 })
    await expect(results).toContainText('203.0.113.', { timeout: 30_000 })
    await expect(results).toContainText('不可用', { timeout: 30_000 })
    await page.getByTestId('proxy-import-drop-failed').click()
    await expect(page.locator('.n-message').filter({ hasText: '已删除 1 个不可用的代理' })).toBeVisible()
    await page.getByRole('button', { name: '完成' }).click()
    const saved = await api<{ host: string; port: number }[]>(page, 'GET', `/api/workspaces/${workspaceId}/proxies`)
    expect(saved.map((p) => `${p.host}:${p.port}`).sort()).toEqual(['mock-platforms:1080', 'mock-platforms:9100'])
  })
})

test('@fresh a login is checked in the background and the account drawer shows what happened', async ({ page }) => {
  test.setTimeout(120_000)
  const workspaceId = await openWorkspace(page)
  const ACCOUNT = '樱花主号'
  await nav(page, '平台账号')
  await page.getByTestId('view-list').click()
  const account = row(page, ACCOUNT)
  const toast = (text: string) => page.locator('.n-message').filter({ hasText: text })

  await test.step('the drawer opens from the account name, with a link of its own', async () => {
    await account.getByTestId('account-open').click()
    const drawer = page.getByTestId('account-drawer')
    await expect(drawer).toBeVisible()
    await expect(page).toHaveURL(/[?&]account=/)
    await expect(page.locator('.n-drawer')).toContainText('浏览器环境')
    await expect(page.getByTestId('drawer-jobs').locator('li')).not.toHaveCount(0)
  })

  await test.step('checking from the drawer opens the platform in the background and says it is signed in', async () => {
    await page.getByTestId('drawer-check').click()
    await expect(toast(`「${ACCOUNT}」登录正常`)).toBeVisible({ timeout: 60_000 })
    const activity = page.getByTestId('account-activity')
    await expect(activity.locator('.n-timeline-item').first()).toContainText('检查登录', { timeout: 20_000 })
    await expect(activity.locator('.n-timeline-item').first()).toContainText('登录正常')
    await page.reload()
    await expect(page.getByTestId('account-drawer')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page).not.toHaveURL(/[?&]account=/)
  })

  await test.step('a check that meets a platform verification pauses the account until it passes', async () => {
    await mock('mode', { platform: 'xiaohongshu', mode: 'challenge' })
    await account.locator('.n-checkbox').click()
    await page.getByTestId('batch-check').click()
    await expect(toast('已开始检查 1 个账号')).toBeVisible()
    await expect(account).toContainText('需要验证', { timeout: 60_000 })
    await expect(account).toContainText('已暂停')

    await mock('mode', { platform: 'xiaohongshu', mode: 'normal' })
    await account.getByRole('button', { name: `${ACCOUNT} 的更多操作` }).click()
    await page.locator('.n-dropdown-option').filter({ hasText: '检查登录状态' }).click()
    await expect(toast(`「${ACCOUNT}」登录正常`)).toBeVisible({ timeout: 60_000 })
    await expect(account).toContainText('正常')
    await expect(account).not.toContainText('已暂停')
    expect(page.url()).toContain(workspaceId)
  })
})

test('@fresh accounts are added from a pasted table and exported for a spreadsheet', async ({ page }) => {
  test.setTimeout(90_000)
  const workspaceId = await openWorkspace(page)
  await nav(page, '平台账号')
  await page.getByTestId('view-list').click()

  await test.step('pasted rows are previewed, and only the new ones are added', async () => {
    await page.getByTestId('import-accounts').click()
    await page
      .getByTestId('account-import-text')
      .locator('textarea')
      .fill(['平台\t名称\t平台 ID\t标签', '抖音\t导入·美食号\tdy_e2e_1\t美食、导入', '快手\t导入·家居号\t\t导入', '小红书\t樱花主号', '微博\t微博号'].join('\n'))
    await page.getByTestId('account-import-check').click()
    const preview = page.getByTestId('account-import-preview')
    await expect(preview.locator('tbody tr')).toHaveCount(4)
    await expect(preview).toContainText('已经有同名的账号')
    await expect(preview).toContainText('不认识的平台「微博」')
    await page.getByTestId('account-import-save').click()
    await expect(page.getByTestId('account-import-done')).toContainText('已添加 2 个账号')
    await page.getByTestId('account-import-login').click()
    await expect(page).toHaveURL(/[?&]state=logged_out/)
    await expect(row(page, '导入·美食号')).toContainText('美食')
    await expect(row(page, '导入·家居号')).toContainText('未登录')
  })

  await test.step('the 工作台 lists the accounts to log in and opens them', async () => {
    await page.goto(`/w/${workspaceId}`)
    const line = page.getByTestId('attention-item').filter({ hasText: '个账号需要登录' })
    await expect(line).toBeVisible()
    await line.getByRole('button', { name: '去登录' }).click()
    await expect(page).toHaveURL(/[?&]state=logged_out/)
    await expect(row(page, '导入·美食号')).toBeVisible()
  })

  let exported = ''
  await test.step('the list is exported with the columns an import reads', async () => {
    await page.goto(`/w/${workspaceId}/accounts?q=${encodeURIComponent('导入·')}`)
    await expect(rows(page)).toHaveCount(2)
    const downloading = page.waitForEvent('download')
    await page.getByTestId('export-accounts').click()
    const file = await downloading
    expect(file.suggestedFilename()).toMatch(/^平台账号-\d{8}-\d{4}\.csv$/)
    exported = (await file.path())!
    const text = await readFile(exported, 'utf-8')
    expect(text.charCodeAt(0)).toBe(0xfeff)
    expect(text.split('\r\n')[0]).toMatch(/^.平台,名称,平台 ID,标签,备注,代理,负责人,执行节点,状态/)
    expect(text).toContain('抖音,导入·美食号,dy_e2e_1,美食、导入,,直连,,本机,未登录')
    expect(text.trim().split('\r\n')).toHaveLength(3)
  })

  await test.step('the exported file imported again adds nothing', async () => {
    await page.getByTestId('import-accounts').click()
    await page.getByTestId('account-import-file').setInputFiles(exported)
    const preview = page.getByTestId('account-import-preview')
    await expect(preview.locator('tbody tr')).toHaveCount(2)
    // 导入·美食号 is matched by its platform ID, 导入·家居号 (which has none) by its name.
    await expect(preview.getByText('已经有平台 ID 相同的账号')).toHaveCount(1)
    await expect(preview.getByText('已经有同名的账号')).toHaveCount(1)
    await expect(page.getByTestId('account-import-save')).toBeDisabled()
    await page.keyboard.press('Escape')
  })

  await test.step('the template is filled in, the problem rows are downloaded and the good row is added', async () => {
    await page.getByTestId('import-accounts').click()
    const downloading = page.waitForEvent('download')
    await page.getByTestId('account-import-template').click()
    const template = await downloading
    expect(template.suggestedFilename()).toBe('批量添加平台账号-模板.csv')
    const text = await readFile((await template.path())!, 'utf-8')
    const lines = text.trimEnd().split('\r\n')
    expect(lines[0]).toBe('\uFEFF平台,名称,平台 ID,标签,备注,代理,负责人,执行节点')
    expect(lines.slice(1).every((line) => /^"?#/.test(line))).toBe(true)

    // Two rows filled in under the examples; the first names a proxy that does not exist.
    const bad = lines.length + 1
    const good = lines.length + 2
    const filled = join(test.info().outputDir, 'filled-template.csv')
    await mkdir(test.info().outputDir, { recursive: true })
    await writeFile(filled, `${text}抖音,导入·没有代理的号,,,,不存在的代理,,\r\n快手,导入·模板号,ks_e2e_1,模板,,直连,,\r\n`)
    await page.getByTestId('account-import-file').setInputFiles(filled)

    const summary = page.getByTestId('account-import-summary')
    await expect(summary).toContainText('1 行可以添加')
    await expect(summary).toContainText('1 行有问题')
    await expect(summary).toContainText(`${lines.length - 1} 行说明和示例已跳过`)
    await expect(page.getByTestId('account-import-unknown')).toHaveCount(0)
    const preview = page.getByTestId('account-import-preview')
    await expect(preview.locator('tbody tr')).toHaveCount(2)
    await page.getByTestId('account-import-only-problems').click()
    await expect(preview.locator('tbody tr')).toHaveCount(1)
    const problem = preview.locator(`tr[data-row="${bad}"]`)
    await expect(problem).toContainText('没有叫「不存在的代理」的代理')
    await expect(problem.locator('td.bad')).toHaveText('不存在的代理')

    const downloadingProblems = page.waitForEvent('download')
    await page.getByTestId('account-import-download-problems').click()
    const problems = await readFile((await (await downloadingProblems).path())!, 'utf-8')
    expect(problems.split('\r\n')[0]).toBe('\uFEFF行号,问题,平台,名称,平台 ID,标签,备注,代理,负责人,执行节点')
    expect(problems).toContain(`\r\n${bad},没有叫「不存在的代理」的代理，先在「代理」里添加,抖音,导入·没有代理的号,,,,不存在的代理,,\r\n`)
    expect(problems.trimEnd().split('\r\n')).toHaveLength(2)

    await page.getByTestId('account-import-save').click()
    await expect(page.getByTestId('account-import-done')).toContainText('已添加 1 个账号，1 行没有添加')
    const added = page.getByTestId('account-import-added')
    await expect(added.locator('tbody tr')).toHaveCount(1)
    await expect(added.locator(`tr[data-row="${good}"]`)).toContainText('导入·模板号')
    const notAdded = page.getByTestId('account-import-not-added')
    await expect(notAdded.locator('tbody tr')).toHaveCount(1)
    await expect(notAdded.locator(`tr[data-row="${bad}"]`)).toContainText('没有叫「不存在的代理」的代理')
    await page.getByRole('button', { name: '完成' }).click()
    await expect(row(page, '导入·模板号')).toContainText('未登录')
  })

  await test.step('the added accounts are removed again', async () => {
    await expect(rows(page)).toHaveCount(3)
    await page.locator('.accounts thead .n-checkbox').click()
    await page.getByTestId('batch-bar').getByRole('button', { name: '删除' }).click()
    await page.locator('.n-dialog').getByRole('button', { name: '删除' }).click()
    await expect(page.locator('.n-message').filter({ hasText: '已删除 3 个账号' })).toBeVisible()
  })
})
