import { expect, test, type Page } from '@playwright/test'

import { ADMIN, DATABASE, login, WORKSPACE } from './support'

/**
 * `@fresh` runs against an empty data volume; `@persisted` runs after the container has been
 * recreated on the same volume (and database). e2e/run.sh drives both phases. Files run in name
 * order, so this one (first-run setup) comes before works.spec.ts, writing-*.spec.ts and
 * zz-publishing.spec.ts.
 */

async function expectWorkspaceHome(page: Page) {
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  await expect(page.getByText(WORKSPACE, { exact: true }).first()).toBeVisible()
  await expect(page.getByRole('menuitem', { name: '工作台', exact: true })).toBeVisible()
  await expect(page.getByTestId('stat')).toHaveCount(6)
}

test('@fresh first-run setup creates the owner and opens the workspace', async ({ page }) => {
  const token = process.env.E2E_SETUP_TOKEN
  expect(token, 'E2E_SETUP_TOKEN must be set').toBeTruthy()

  await page.goto('/')
  await expect(page).toHaveURL(/\/setup$/)

  await test.step('a wrong token is rejected', async () => {
    await page.locator('input[name=setup_token]').fill('not-the-token')
    await page.locator('input[name=email]').fill(ADMIN.email)
    await page.locator('input[name=display_name]').fill(ADMIN.name)
    await page.locator('input[name=password]').fill(ADMIN.password)
    await page.locator('input[name=workspace_name]').fill(WORKSPACE)
    await page.getByRole('button', { name: '创建并进入' }).click()
    await expect(page.getByText('初始化令牌不正确')).toBeVisible()
  })

  await test.step('the right token creates the owner and logs in', async () => {
    await page.locator('input[name=setup_token]').fill(token!)
    await page.getByRole('button', { name: '创建并进入' }).click()
    await expectWorkspaceHome(page)
    await expect(page.getByText(ADMIN.name)).toBeVisible()
  })

  await test.step('setup cannot run twice', async () => {
    const status = await page.request.get('/api/setup')
    expect(await status.json()).toEqual({ required: false })
  })
})

test('@fresh the workbench, 新建 menu, command palette and settings', async ({ page }) => {
  await page.goto('/')
  await login(page)
  await expectWorkspaceHome(page)

  await test.step('a new workspace shows the setup checklist with nothing done', async () => {
    const steps = page.getByTestId('setup-step')
    await expect(steps).toHaveCount(5)
    await expect(steps.and(page.locator('[data-done="true"]'))).toHaveCount(0)
    await expect(page.getByTestId('setup-checklist')).toContainText('接入 AI 模型')
  })

  await test.step('with nothing to handle yet, the 需要处理 card says so', async () => {
    await expect(page.getByTestId('attention')).toContainText('没有需要你处理的事')
    await expect(page.getByTestId('workbench-headline')).toHaveText('一切正常，今天想做点什么？')
  })

  await test.step('the account menu shows the role in this workspace', async () => {
    await page.getByRole('button', { name: '账户菜单' }).click()
    await expect(page.getByText(`${WORKSPACE} · 所有者`)).toBeVisible()
    await page.keyboard.press('Escape')
  })

  await test.step('the 新建 menu lists every create action', async () => {
    await page.getByRole('button', { name: '新建', exact: true }).click()
    const options = page.locator('.n-dropdown-option')
    await expect(options).toHaveText(['新建作品', '上传素材', '保存网页链接', '记一条笔记', '新建 AI 对话', '新建 AI 任务', '添加平台账号'])
    await page.keyboard.press('Escape')
  })

  await test.step('the command palette opens pages and settings', async () => {
    await page.keyboard.press('Control+k')
    const palette = page.getByRole('dialog', { name: '搜索或执行命令' })
    await palette.getByRole('combobox').fill('关于')
    await expect(palette.getByRole('option').first()).toContainText('关于与诊断')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/settings\/about$/)
    await expect(page.getByRole('heading', { name: '关于与诊断', level: 1 })).toBeVisible()
    await expect(page.getByText(DATABASE, { exact: true })).toBeVisible()
  })

  await test.step('settings pages are grouped in their own navigation', async () => {
    const settingsNav = page.getByRole('navigation', { name: '设置导航' })
    for (const label of ['外观与账户', 'MCP 与令牌', '成员', 'AI 模型', '联网搜索', '操作记录', '关于与诊断']) {
      await expect(settingsNav.getByRole('menuitem', { name: label, exact: true })).toBeVisible()
    }
    await settingsNav.getByRole('menuitem', { name: '外观与账户', exact: true }).click()
    await expect(page).toHaveURL(/\/settings\/appearance$/)
    await expect(page.getByText(ADMIN.email)).toBeVisible()
  })
})

test('@fresh login, logout, deep links and CSRF', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)

  await test.step('a wrong password shows an error', async () => {
    await login(page, 'definitely-wrong')
    await expect(page.getByText('邮箱或密码不正确')).toBeVisible()
  })

  let home = ''
  await test.step('the right password opens the workspace', async () => {
    await login(page)
    await expectWorkspaceHome(page)
    home = new URL(page.url()).pathname
  })

  await test.step('state-changing API calls without the CSRF header are refused', async () => {
    const response = await page.request.post('/api/auth/logout')
    expect(response.status()).toBe(403)
    expect((await response.json()).error.code).toBe('csrf_failed')
    await page.reload()
    await expectWorkspaceHome(page)
  })

  await test.step('logout returns to the login page', async () => {
    await page.getByRole('button', { name: '账户菜单' }).click()
    await page.getByText('退出登录', { exact: true }).click()
    await expect(page).toHaveURL(/\/login$/)
  })

  await test.step('a deep link survives the login redirect', async () => {
    await page.goto(home)
    await expect(page).toHaveURL(/\/login\?redirect=/)
    await login(page)
    await expect(page).toHaveURL(new RegExp(`${home}$`))
    await expectWorkspaceHome(page)
  })

  await test.step('unknown workspaces are not found', async () => {
    const response = await page.request.get('/api/workspaces/00000000-0000-7000-8000-000000000000')
    expect(response.status()).toBe(404)
  })
})

test('@persisted account and workspace survive a container rebuild', async ({ page }) => {
  const status = await page.request.get('/api/setup')
  expect(await status.json()).toEqual({ required: false })

  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await login(page)
  await expectWorkspaceHome(page)

  const health = await (await page.request.get('/api/health')).json()
  expect(health).toMatchObject({ status: 'ok', database: DATABASE })
})
