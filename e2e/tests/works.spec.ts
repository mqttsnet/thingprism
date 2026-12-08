import { readFile } from 'node:fs/promises'

import { expect, test, type Page } from '@playwright/test'

import { draftSaved, openWorkspace, png, unzip } from './support'

/**
 * M1 acceptance (docs/claude-handoff.md): a Chinese work with two images goes through save,
 * close, reopen and export with image order and captions intact; two windows editing the same
 * paragraph detect the conflict and the other text can be recovered; images in use cannot be
 * deleted; everything is still there after the container is rebuilt (@persisted).
 */

const TITLE = '春天的公园'
const CAPTIONS = ['樱花树下', '湖面的倒影']
const IMAGES = [
  { name: '樱花.png', mimeType: 'image/png', buffer: png([232, 121, 143]) },
  { name: '湖面.png', mimeType: 'image/png', buffer: png([58, 160, 200]) },
]

const editorBody = (page: Page) => page.locator('.tp-editor')
const captions = (page: Page) => page.getByLabel('图注', { exact: true })

async function newWork(page: Page) {
  await page.getByRole('menuitem', { name: '创作' }).click()
  await page.getByRole('button', { name: '新建作品' }).click()
  await expect(page).toHaveURL(/\/works\/[0-9a-f-]{36}\/edit$/)
  await expect(editorBody(page)).toBeVisible()
}

async function captionValues(page: Page): Promise<string[]> {
  return captions(page).evaluateAll((inputs) => inputs.map((i) => (i as HTMLInputElement).value))
}

async function exportFile(page: Page, label: string): Promise<{ name: string; bytes: Buffer }> {
  await page.getByRole('button', { name: '导出' }).click()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByText(label, { exact: true }).click()])
  return { name: download.suggestedFilename(), bytes: await readFile((await download.path())!) }
}

test('@fresh a Chinese work with two images keeps order and captions through save, reopen and export', async ({
  page,
}) => {
  test.setTimeout(90_000)
  await openWorkspace(page)
  await newWork(page)
  const putBodies: string[] = []
  page.on('request', (r) => {
    if (r.method() === 'PUT' && r.url().endsWith('/draft')) putBodies.push(r.postData() ?? '')
  })

  await test.step('write the title and two paragraphs, one of them through an input method', async () => {
    await page.getByLabel('标题', { exact: true }).fill(TITLE)
    await editorBody(page).click()
    await page.keyboard.type('第一段：')
    // Compose with an IME: the half-typed pinyin must never be saved, even across the autosave delay.
    const cdp = await page.context().newCDPSession(page)
    await cdp.send('Input.imeSetComposition', { text: 'yinghua', selectionStart: 7, selectionEnd: 7 })
    await page.waitForTimeout(2000)
    const saved = draftSaved(page, '樱花开了')
    await cdp.send('Input.insertText', { text: '樱花' })
    await page.keyboard.type('开了。')
    await page.keyboard.press('Enter')
    await page.keyboard.type('第二段：湖边有人在钓鱼。')
    await saved
    expect(putBodies.some((body) => body.includes('yinghua'))).toBe(false)
  })

  await test.step('an interrupted upload is reported and inserts nothing', async () => {
    await editorBody(page).locator('p').first().click()
    await page.keyboard.press('End')
    await page.getByRole('button', { name: '图片', exact: true }).click()
    await page.route(
      (url) => url.pathname.endsWith('/assets') && url.searchParams.has('filename'),
      (route) => route.abort('connectionreset'),
      { times: 1 },
    )
    await page.locator('.n-modal input[type=file]').setInputFiles([IMAGES[0]!])
    await expect(page.getByText('「樱花.png」上传失败：网络连接中断')).toBeVisible()
    await expect(page.getByRole('button', { name: /插入\s*张图片/ })).toBeDisabled()
  })

  await test.step('upload two images and insert them in the order picked', async () => {
    await page.locator('.n-modal input[type=file]').setInputFiles(IMAGES)
    await page.getByRole('button', { name: '插入 2 张图片' }).click()
    await expect(captions(page)).toHaveCount(2)
    await captions(page).nth(0).fill(CAPTIONS[0]!)
    // The second caption through an input method as well.
    await captions(page).nth(1).click()
    const cdp = await page.context().newCDPSession(page)
    await cdp.send('Input.imeSetComposition', { text: 'humian', selectionStart: 6, selectionEnd: 6 })
    await page.waitForTimeout(2000)
    const saved = draftSaved(page, CAPTIONS[1]!)
    await cdp.send('Input.insertText', { text: CAPTIONS[1]! })
    await saved
    expect(putBodies.some((body) => body.includes('"caption":"humian'))).toBe(false)
  })

  await test.step('moving an image and undoing it saves the undone order', async () => {
    await page.getByRole('button', { name: '下移图片' }).first().click()
    await expect.poll(() => captionValues(page)).toEqual([...CAPTIONS].reverse())
    const undone = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.ok() && /樱花树下.*湖面的倒影/.test(r.request().postData() ?? ''),
    )
    await page.keyboard.press('ControlOrMeta+z')
    await expect.poll(() => captionValues(page)).toEqual(CAPTIONS)
    await undone
  })

  await test.step('set the second image as cover and save a revision', async () => {
    await page.getByRole('button', { name: '设为封面' }).nth(1).click()
    await expect(page.locator('.cover-badge')).toHaveCount(1)
    await page.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText('已保存为新的修订')).toBeVisible()
  })

  await test.step('close the editor and reopen the work', async () => {
    await page.getByRole('menuitem', { name: '作品库' }).click()
    await expect(page).toHaveURL(/\/works$/)
    await page.locator(`[data-work-title="${TITLE}"]`).click()
    await expect(page.getByRole('heading', { name: TITLE, level: 1 }).first()).toBeVisible()
    await expect(page.locator('article.tp-doc figcaption')).toHaveText(CAPTIONS)
    await expect(page.locator('article.tp-doc p')).toHaveText(['第一段：樱花开了。', '第二段：湖边有人在钓鱼。'])

    await page.getByRole('button', { name: '编辑' }).click()
    await expect(captions(page)).toHaveCount(2)
    expect(await captionValues(page)).toEqual(CAPTIONS)
    await expect(page.getByLabel('标题', { exact: true })).toHaveValue(TITLE)
    await page.getByRole('menuitem', { name: '作品库' }).click()
    await page.locator(`[data-work-title="${TITLE}"]`).click()
  })

  await test.step('export as an HTML package, Markdown and plain text', async () => {
    const html = await exportFile(page, 'HTML 网页包（含图片）')
    expect(html.name).toMatch(/^春天的公园-v\d+\.zip$/)
    const site = unzip(html.bytes)
    expect([...site.keys()]).toEqual(['index.html', 'assets/01-樱花.png', 'assets/02-湖面.png'])
    expect(site.get('assets/01-樱花.png')!.equals(IMAGES[0]!.buffer)).toBe(true)
    expect(site.get('assets/02-湖面.png')!.equals(IMAGES[1]!.buffer)).toBe(true)
    const index = site.get('index.html')!.toString('utf8')
    expect(index).toMatch(/assets\/01-樱花\.png[\s\S]*樱花树下[\s\S]*assets\/02-湖面\.png[\s\S]*湖面的倒影/)
    expect(index).toContain('og:image')

    const markdown = unzip((await exportFile(page, 'Markdown（含图片）')).bytes)
    const md = [...markdown.entries()].find(([name]) => name.endsWith('.md'))![1].toString('utf8')
    expect(md).toMatch(/^# 春天的公园/)
    expect(md).toMatch(/樱花树下[\s\S]*assets\/01-樱花\.png[\s\S]*湖面的倒影[\s\S]*assets\/02-湖面\.png/)

    const text = (await exportFile(page, '纯文本')).bytes.toString('utf8')
    expect(text).toBe('春天的公园\n\n第一段：樱花开了。\n\n[图片：樱花树下]\n\n[图片：湖面的倒影]\n\n第二段：湖边有人在钓鱼。\n')
  })
})

test('@fresh images used by a work cannot be deleted', async ({ page }) => {
  await openWorkspace(page)
  await page.getByRole('menuitem', { name: '素材' }).click()
  const card = page.locator('[data-asset-name="樱花.png"]')
  await expect(card.getByText(/被引用 \d+/)).toBeVisible()
  await page.getByRole('button', { name: '樱花.png 的操作' }).click()
  await page.getByText('删除', { exact: true }).click()
  await page.locator('.n-dialog').getByRole('button', { name: '删除' }).click()
  await expect(page.getByText(/仍被 \d+ 个修订、\d+ 个草稿使用，不能删除/)).toBeVisible()
  await expect(card).toBeVisible()
})

test('@fresh two windows editing the same paragraph detect the conflict and the other text can be recovered', async ({
  page,
  context,
}) => {
  test.setTimeout(90_000)
  await openWorkspace(page)
  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill('冲突测试')
  await editorBody(page).click()
  const first = draftSaved(page, '共同的段落')
  await page.keyboard.type('共同的段落。')
  await first

  // A second window on the same draft.
  const other = await context.newPage()
  await other.goto(page.url())
  await expect(other.getByLabel('标题', { exact: true })).toHaveValue('冲突测试')
  await editorBody(other).click()
  await other.keyboard.press('ControlOrMeta+End')

  // The first window saves its change to the paragraph first …
  await editorBody(page).click()
  await page.keyboard.press('ControlOrMeta+End')
  const fromFirst = draftSaved(page, '窗口一的修改')
  await page.keyboard.type('窗口一的修改。')
  await fromFirst

  // … so the second window's save of the same paragraph is a conflict.
  await other.keyboard.type('窗口二的修改。')
  const dialog = other.getByTestId('conflict-dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.getByText('共同的段落。窗口二的修改。')).toBeVisible()
  await expect(dialog.getByText('共同的段落。窗口一的修改。')).toBeVisible()

  await dialog.getByRole('button', { name: '保留这个窗口的内容' }).click()
  await expect(dialog).toBeHidden()
  await expect(other.getByTestId('save-status')).toContainText('草稿已保存')
  await expect(editorBody(other)).toContainText('窗口二的修改')

  // The first window's text was kept as a revision and can be restored.
  await other.getByRole('button', { name: '历史' }).click()
  await other.getByRole('button', { name: /冲突时保留/ }).click()
  await expect(other.locator('.n-modal').getByText('共同的段落。窗口一的修改。')).toBeVisible()
  await other.getByRole('button', { name: '恢复为当前版本' }).click()
  await expect(editorBody(other)).toContainText('共同的段落。窗口一的修改。')
  await expect(editorBody(other)).not.toContainText('窗口二的修改')
  await other.close()
})

test('@fresh edits made while offline are kept and synced when the connection returns', async ({ page, context }) => {
  await openWorkspace(page)
  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill('离线测试')
  await editorBody(page).click()
  const online = draftSaved(page, '在线写的')
  await page.keyboard.type('在线写的。')
  await online

  await context.setOffline(true)
  await page.keyboard.type('断网时写的。')
  await expect(page.getByTestId('save-status')).toContainText('连不上服务器')
  const synced = draftSaved(page, '断网时写的')
  await context.setOffline(false)
  await synced
  await expect(page.getByTestId('save-status')).toContainText('草稿已保存')
})

test('@persisted works and their images survive a container rebuild', async ({ page }) => {
  await openWorkspace(page)
  await page.getByRole('menuitem', { name: '作品库' }).click()
  await page.locator(`[data-work-title="${TITLE}"]`).click()
  await expect(page.locator('article.tp-doc figcaption')).toHaveText(CAPTIONS)
  const images = page.locator('article.tp-doc figure img')
  await expect(images).toHaveCount(2)
  for (const image of await images.all()) {
    await image.scrollIntoViewIfNeeded()
    await expect.poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0)
  }
  await expect(page.locator('[data-revision]').first()).toBeVisible()
})
