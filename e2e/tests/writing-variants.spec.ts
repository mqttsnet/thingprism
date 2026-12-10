import { readFile } from 'node:fs/promises'

import { expect, test, type Page } from '@playwright/test'

import { MockServices, MODEL_KEY, MODEL_URL } from './mock-services'
import { addModelService, addToSelect, captions, draftSaved, editorBody, insertImages, nav, newWork, openWorkspace, png, unzip } from './support'

/**
 * M3 acceptance (docs/claude-handoff.md): one work becomes platform versions that are edited on
 * their own and checked against each platform's rules; a later change to the master is reported,
 * compared and taken only on request, keeping what was edited for the platform; a version exports
 * as a publishing package; and the assistant adapts a version for its platform, replacing it only
 * when accepted. Model replies are scripted by the mock service.
 *
 * This file runs after writing-assistant.spec.ts, which expects a workspace without a model; it
 * adds the mock model itself only when there is none.
 */

const mock = new MockServices()
test.beforeAll(async () => {
  await mock.start()
})
test.afterAll(async () => {
  await mock.stop()
})

const TITLE = '手作陶杯上新'
const LINES = ['一只手作的陶杯。', '青色的釉面，每一只都不一样。']
const ADDED = '容量 300ml，可以进洗碗机。'
const XHS_TITLE = '手作陶杯｜青釉'

const tabs = (page: Page) => page.getByRole('navigation', { name: '母稿与平台稿' })
const issue = (page: Page, code: string) => page.locator(`[data-testid=variant-issue][data-code=${code}]`)
const variantText = (page: Page) => page.getByLabel('平台稿正文', { exact: true })
const variantTitle = (page: Page) => page.getByLabel('平台稿标题', { exact: true })
const topics = (page: Page) => page.locator('.n-form-item').filter({ hasText: '话题' }).locator('.n-tag')

async function openTab(page: Page, name: string) {
  await tabs(page).getByRole('link', { name, exact: false }).click()
}

async function exportPackage(page: Page) {
  // A menu still fading out from an earlier export ignores clicks (see exportFile in works.spec.ts).
  const label = '下载发布包（文案和按顺序编号的图片）'
  const menu = page.locator('.n-dropdown-menu').filter({ has: page.getByText(label, { exact: true }) })
  await expect(menu).toBeHidden()
  await page.getByRole('button', { name: '导出' }).click()
  const [download] = await Promise.all([page.waitForEvent('download'), menu.getByText(label, { exact: true }).click()])
  return { name: download.suggestedFilename(), entries: unzip(await readFile((await download.path())!)) }
}

/** The mock model, unless an earlier file already set one up. */
async function ensureModel(page: Page, back: string) {
  await nav(page, '设置')
  await page.getByRole('menuitem', { name: 'AI 模型', exact: true }).click()
  await expect(page.getByTestId('ai-settings')).toBeVisible()
  if ((await page.getByTestId('provider').count()) === 0) {
    const form = await addModelService(page)
    await form.getByLabel('名称', { exact: true }).fill('写作模型')
    await form.getByLabel('服务地址', { exact: true }).fill(MODEL_URL)
    await form.getByLabel('API Key', { exact: true }).fill(MODEL_KEY)
    await addToSelect(form, '可用模型', 'mock-writer')
    await form.getByRole('button', { name: '保存并测试' }).click()
    await expect(page.getByTestId('provider').first()).toContainText('连接正常')
  }
  await page.goto(back)
}

test('@fresh a work becomes platform versions that are checked, follow the master on request and export', async ({
  page,
}) => {
  test.setTimeout(120_000)
  await openWorkspace(page)
  await newWork(page)

  await test.step('a master with two paragraphs and two images', async () => {
    await page.getByLabel('标题', { exact: true }).fill(TITLE)
    await editorBody(page).click()
    await page.keyboard.type(LINES[0]!)
    await page.keyboard.press('Enter')
    await page.keyboard.type(LINES[1]!)
    await page.getByRole('button', { name: '图片', exact: true }).click()
    await page.locator('.n-modal input[type=file]').setInputFiles([
      { name: '杯身.png', mimeType: 'image/png', buffer: png([90, 160, 170]) },
      { name: '杯底.png', mimeType: 'image/png', buffer: png([200, 190, 170]) },
    ])
    await insertImages(page, 2)
    const saved = draftSaved(page, '杯底')
    await captions(page).nth(1).fill('杯底')
    await saved
  })

  await test.step('three platform versions are made from it in one go', async () => {
    await tabs(page).getByRole('button', { name: '平台稿' }).click()
    const dialog = page.getByTestId('create-variants')
    for (const id of ['xiaohongshu', 'douyin', 'xianyu']) await dialog.locator(`[data-platform=${id}]`).click()
    // This test edits by hand; the assistant's rewrite after creating is covered further down.
    await dialog.getByRole('checkbox', { name: /让 AI 按平台规则改写/ }).uncheck()
    await dialog.getByRole('button', { name: '创建 3 份平台稿' }).click()
    await expect(page).toHaveURL(/\/variants\/[0-9a-f-]{36}$/)
    await expect(page.getByRole('heading', { name: '小红书平台稿' })).toBeVisible()
    // Pictures first and plain text, one paragraph per block.
    await expect(variantText(page)).toHaveValue(LINES.join('\n\n'))
    await expect(page.getByTestId('image-strip').locator('figure')).toHaveCount(2)
    await expect(page.getByTestId('phone-preview')).toContainText(TITLE)
  })

  await test.step('each version is checked against its platform', async () => {
    const saved = draftSaved(page, '这个标题写得太长了')
    await variantTitle(page).fill('这个标题写得太长了，小红书的标题最多只能写二十个字')
    await saved
    await expect(issue(page, 'title_too_long')).toBeVisible()
    await expect(page.getByTestId('title-count')).toContainText('/20')

    await variantTitle(page).fill(XHS_TITLE)
    await addToSelect(page, '话题', '陶瓷')
    await expect(topics(page)).toHaveText(['陶瓷'])
    // The title has 手作 in it too: wait for the save that carries both topics.
    const tagged = draftSaved(page, '"tags":["陶瓷","手作"]')
    await addToSelect(page, '话题', '#手作')
    await tagged
    await page.keyboard.press('Escape')
    await expect(topics(page)).toHaveText(['陶瓷', '手作'])
    await expect(page.getByTestId('variant-checks')).toContainText('符合小红书的规则')
    await expect(page.getByTestId('phone-preview')).toContainText('#陶瓷 #手作')
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await expect(page.getByText('已保存为新的修订')).toBeVisible()

    await openTab(page, '抖音')
    await expect(page.getByRole('heading', { name: '抖音平台稿' })).toBeVisible()
    await expect(issue(page, 'video_missing')).toBeVisible()

    await openTab(page, '闲鱼')
    await expect(issue(page, 'price_missing')).toBeVisible()
    const priced = draftSaved(page, '"price":"88"')
    await page.getByLabel('售价', { exact: true }).fill('88')
    await priced
    await expect(issue(page, 'price_missing')).toBeHidden()
    await expect(page.getByTestId('phone-preview')).toContainText('88')
  })

  await test.step('a change to the master is reported, compared and taken only on request', async () => {
    await openTab(page, '母稿')
    await expect(editorBody(page)).toBeVisible()
    await editorBody(page).locator('p').last().click()
    await page.keyboard.press('End')
    const saved = draftSaved(page, '洗碗机')
    await page.keyboard.press('Enter')
    await page.keyboard.type(ADDED)
    await saved
    // On a fast machine the toast of the platform version's save above is still up: let it go, so
    // the one below is this save's.
    await expect(page.getByText('已保存为新的修订')).toBeHidden()
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await expect(page.getByText('已保存为新的修订')).toBeVisible()

    await openTab(page, '小红书')
    const notice = page.getByTestId('upstream-notice')
    await expect(notice).toContainText('母稿已更新')
    await expect(variantText(page)).not.toHaveValue(new RegExp(ADDED))
    await notice.getByRole('button', { name: '对照更新' }).click()
    const dialog = page.getByTestId('upstream-dialog')
    await expect(dialog.getByTestId('master-diff')).toContainText(ADDED)
    await expect(dialog.getByTestId('current-text')).not.toContainText(ADDED)
    await expect(dialog.getByTestId('proposed-text')).toContainText(ADDED)
    await dialog.getByRole('button', { name: '用母稿更新' }).click()
    await expect(dialog).toBeHidden()

    await expect(variantText(page)).toHaveValue([...LINES, ADDED].join('\n\n'))
    // What was edited for the platform stays.
    await expect(variantTitle(page)).toHaveValue(XHS_TITLE)
    await expect(topics(page)).toHaveText(['陶瓷', '手作'])
    await expect(notice).toBeHidden()

    await page.getByRole('button', { name: '历史', exact: true }).click()
    await expect(page.locator('.n-drawer [data-revision]').first()).toContainText('按母稿更新')
    await page.keyboard.press('Escape')
  })

  await test.step('the version exports as a package with numbered pictures', async () => {
    const { name, entries } = await exportPackage(page)
    expect(name).toBe(`${XHS_TITLE}-小红书-v3.zip`)
    expect([...entries.keys()].sort()).toEqual(['图片/01.png', '图片/02.png', '文案.txt'])
    const text = entries.get('文案.txt')!.toString('utf8')
    expect(text).toContain(XHS_TITLE)
    expect(text).toContain(ADDED)
    expect(text).toContain('#陶瓷 #手作')
  })

  await test.step('the 平台稿 page lists what still needs attention', async () => {
    await nav(page, '平台稿')
    await expect(page.getByTestId('variant-row')).toHaveCount(3)
    await page.getByRole('switch').click()
    // 抖音 has no video and 闲鱼 is behind the master; 小红书 is up to date and passes.
    await expect(page.getByTestId('variant-row')).toHaveCount(2)
    await expect(page.getByTestId('variant-row').filter({ hasText: '小红书' })).toHaveCount(0)
  })
})

test('@fresh the assistant adapts a version for its platform and replaces it only when accepted', async ({ page }) => {
  test.setTimeout(90_000)
  const workspaceId = await openWorkspace(page)
  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill('周末去公园')
  await editorBody(page).click()
  const saved = draftSaved(page, '湖边')
  await page.keyboard.type('周末去了公园，湖边的樱花开了。')
  await saved

  // With a model set up, a version can be adapted as soon as it is created.
  await ensureModel(page, page.url())
  await expect(editorBody(page)).toContainText('湖边的樱花开了')
  await tabs(page).getByRole('button', { name: '平台稿' }).click()
  const create = page.getByTestId('create-variants')
  await create.locator('[data-platform=xiaohongshu]').click()
  await expect(create.getByRole('checkbox', { name: /让 AI 按平台规则改写/ })).toBeChecked()
  mock.reply('标题：周末公园赏樱\n正文：\n周末去公园，湖边樱花正好。\n\n带上野餐垫，坐一下午。\n话题：#赏樱 #周末去哪儿')
  await create.getByRole('button', { name: '创建 1 份平台稿' }).click()
  await expect(page.getByRole('heading', { name: '小红书平台稿' })).toBeVisible()
  expect(page.url()).toContain(workspaceId)

  // The panel opens and asks for the rewrite by itself, once.
  const toggle = page.getByRole('button', { name: 'AI 助手', exact: true })
  await expect(toggle).toHaveAttribute('aria-pressed', 'true')
  const panel = page.getByTestId('assistant')
  await expect(panel.getByRole('button', { name: '按小红书改写' })).toBeVisible()
  const suggestion = panel.getByTestId('suggestion-adapt')
  await expect(suggestion).toContainText('周末公园赏樱')
  await expect(suggestion).toContainText('#赏樱')
  await expect(suggestion).toHaveCount(1)
  expect(mock.lastPrompt()).toContain('小红书')
  expect(mock.lastPrompt()).toContain('湖边的樱花开了')
  // Nothing changes until it is accepted.
  await expect(variantTitle(page)).toHaveValue('周末去公园')

  await panel.getByRole('button', { name: '替换平台稿' }).click()
  await expect(variantTitle(page)).toHaveValue('周末公园赏樱')
  await expect(variantText(page)).toHaveValue('周末去公园，湖边樱花正好。\n\n带上野餐垫，坐一下午。')
  await expect(topics(page)).toHaveText(['赏樱', '周末去哪儿'])

  // On a 1280px screen the panel takes the preview's column; it is put away from inside.
  await panel.getByRole('button', { name: '收起 AI 助手' }).click()
  await expect(panel).toBeHidden()
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')
  await page.getByRole('button', { name: '历史', exact: true }).click()
  const history = page.locator('.n-drawer [data-revision]')
  // Nothing was edited before accepting, so the state before the AI is revision 1 itself.
  await expect(history).toHaveCount(2)
  await expect(history.nth(0)).toContainText('采纳 AI 建议')
  await expect(history.nth(1)).toContainText('从母稿生成')
})

test('@fresh a platform version is deleted from its editor or from the 平台稿 page', async ({ page }) => {
  const title = '旧木箱改书架'
  await openWorkspace(page)
  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill(title)
  await editorBody(page).click()
  const saved = draftSaved(page, '书架')
  await page.keyboard.type('把旧木箱刷了漆，改成书架。')
  await saved

  await tabs(page).getByRole('button', { name: '平台稿' }).click()
  const create = page.getByTestId('create-variants')
  for (const id of ['xiaohongshu', 'xianyu']) await create.locator(`[data-platform=${id}]`).click()
  await create.getByRole('checkbox', { name: /让 AI 按平台规则改写/ }).uncheck()
  await create.getByRole('button', { name: '创建 2 份平台稿' }).click()
  await expect(page.getByRole('heading', { name: '小红书平台稿' })).toBeVisible()

  await test.step('from its editor, which then shows the work', async () => {
    await page.getByTestId('variant-delete').click()
    const confirm = page.locator('.n-dialog').filter({ hasText: '删除这份小红书平台稿？' })
    await expect(confirm).toContainText('母稿不受影响')
    await confirm.getByRole('button', { name: '删除', exact: true }).click()
    await expect(page).toHaveURL(/\/works\/[0-9a-f-]{36}$/)
    await expect(page.locator('.n-message').filter({ hasText: '已删除平台稿' })).toBeVisible()
    await expect(page.getByTestId('work-variant')).toHaveCount(1)
    await expect(page.getByTestId('work-variant')).toHaveAttribute('data-platform', 'xianyu')
  })

  await test.step('from the 平台稿 page', async () => {
    await nav(page, '平台稿')
    await page.getByPlaceholder('搜索标题或作品').fill(title)
    const row = page.getByTestId('variant-row').filter({ hasText: title })
    await expect(row).toHaveCount(1)
    await row.getByRole('button', { name: '删除闲鱼平台稿' }).click()
    await page.locator('.n-popconfirm').filter({ hasText: title }).getByRole('button', { name: '删除', exact: true }).click()
    await expect(row).toHaveCount(0)
    await page.getByPlaceholder('搜索标题或作品').fill('')
    await expect(page.getByTestId('variant-row').filter({ hasText: XHS_TITLE })).toHaveCount(1)
  })
})

test('@persisted platform versions survive a container rebuild', async ({ page }) => {
  await openWorkspace(page)
  await nav(page, '平台稿')
  await expect(page.getByTestId('variant-row').filter({ hasText: XHS_TITLE })).toHaveCount(1)
  await page.getByTestId('variant-row').filter({ hasText: XHS_TITLE }).click()
  await expect(variantText(page)).toHaveValue([...LINES, ADDED].join('\n\n'))
  await expect(topics(page)).toHaveText(['陶瓷', '手作'])
})
