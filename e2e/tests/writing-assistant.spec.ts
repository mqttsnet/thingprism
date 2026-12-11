import { expect, test, type Page } from '@playwright/test'

import { MOCK_HOST, MOCK_MODELS, MOCK_PORT, MockServices, MODEL_KEY, MODEL_URL } from './mock-services'
import { addModelService, addToSelect, captions, captionValues, draftSaved, editorBody, insertImages, nav, newWork, openWorkspace, png } from './support'

/**
 * M2 acceptance (docs/claude-handoff.md), with every model reply scripted by the mock service:
 * without a model the assistant explains why and manual editing keeps working; a wrong service
 * address fails clearly and recovers after the admin fixes it (the synthetic key is kept);
 * a polish suggestion is written to the text only when accepted, with revisions before and after,
 * and restoring the revision before brings back the text and the image order; a change to the
 * selected text during generation is compared before accepting; a draft from saved sources cites
 * them; one conversation generating does not hold up another.
 */

const mock = new MockServices()
test.beforeAll(async () => {
  await mock.start()
})
test.afterAll(async () => {
  await mock.stop()
})

const POLISH = { title: '樱花与湖', before: '公园里的樱花开得很好看，很多人来拍照。', after: '公园里的樱花开得正盛，引来许多人驻足拍照。' }
const CAPTIONS = ['花枝', '湖面']

const panel = (page: Page) => page.getByTestId('assistant')
const replies = (page: Page) => panel(page).getByTestId('assistant-message')
const providerRow = (page: Page) => page.getByTestId('provider').first()

/** Open the assistant beside the editor; it stays open across reloads once opened. */
async function openAssistant(page: Page) {
  const toggle = page.getByRole('button', { name: 'AI 助手', exact: true })
  await expect(toggle).toHaveAttribute('aria-pressed', /true|false/)
  if ((await toggle.getAttribute('aria-pressed')) !== 'true') await toggle.click()
  await expect(panel(page)).toBeVisible()
}

/** Click 测试连接 on the first model and wait for the check to finish. */
async function checkConnection(page: Page) {
  const checked = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/check'))
  await providerRow(page).getByRole('button', { name: '测试连接' }).click()
  expect((await checked).ok()).toBe(true)
}

async function openSettings(page: Page) {
  await nav(page, '设置')
  await page.getByRole('menuitem', { name: 'AI 模型', exact: true }).click()
  await expect(page.getByTestId('ai-settings')).toBeVisible()
}

/**
 * Type the default model's name. A new service offers every model it lists, and the default model
 * accepts a name the service did not list (this one does not answer yet).
 */
async function addModel(form: ReturnType<Page['locator']>, name: string) {
  await addToSelect(form, '默认模型', name)
}

async function selectParagraph(page: Page, index = 0) {
  await editorBody(page).locator('p').nth(index).click({ clickCount: 3 })
  await expect(panel(page).getByTestId('selection-hint')).toContainText('已选中')
}

async function ask(page: Page, text: string) {
  await panel(page).getByLabel('给 AI 的消息').fill(text)
  await panel(page).getByRole('button', { name: '发送' }).click()
}

test('@fresh without a model the assistant says so and manual editing keeps working', async ({ page }) => {
  await openWorkspace(page)
  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill('没有模型时')
  await openAssistant(page)

  const notice = panel(page).getByTestId('ai-unavailable')
  await expect(notice).toContainText('还没有配置 AI 模型')
  await expect(notice).toContainText('手动编辑不受影响')
  await expect(notice.getByRole('link', { name: '前往设置' })).toBeVisible()
  await expect(panel(page).getByRole('button', { name: '初稿' })).toBeDisabled()

  await editorBody(page).click()
  const saved = draftSaved(page, '手动写的一段')
  await page.keyboard.type('手动写的一段。')
  await saved
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByText('已保存为新的修订')).toBeVisible()
})

test('@fresh a wrong model address fails clearly and recovers once the admin fixes it', async ({ page, context }) => {
  test.setTimeout(90_000)
  await openWorkspace(page)

  await test.step('the admin adds a model with a synthetic key and an address that does not answer', async () => {
    await openSettings(page)
    await expect(page.getByTestId('thingroute-onboarding')).toBeVisible()
    const form = await addModelService(page)
    await form.getByLabel('名称', { exact: true }).fill('写作模型')
    await form.getByLabel('服务地址', { exact: true }).fill(`http://${MOCK_HOST}-down:9/v1`)
    await form.getByLabel('API Key', { exact: true }).fill(MODEL_KEY)
    await addModel(form, 'mock-writer')
    await form.getByRole('button', { name: '保存并测试' }).click()
    await expect(page.getByText('已保存「写作模型」')).toBeVisible()
    await expect(providerRow(page)).toContainText('默认')
    await expect(providerRow(page)).toContainText('密钥 …0001')
    await expect(providerRow(page)).not.toContainText(MODEL_KEY)

    await checkConnection(page)
    await expect(providerRow(page)).toContainText('无法连接模型服务')
  })

  await test.step('the assistant reports the failure and the text can still be edited', async () => {
    await newWork(page)
    await page.getByLabel('标题', { exact: true }).fill('模型故障测试')
    await editorBody(page).click()
    await page.keyboard.type('春天来了，公园里很热闹。')
    await openAssistant(page)
    await ask(page, '给这篇文章起个标题')
    await expect(replies(page).last()).toHaveAttribute('data-status', 'failed')
    await expect(replies(page).last().getByRole('alert')).toHaveText('无法连接模型服务，请检查服务地址或网络')

    await editorBody(page).click()
    await page.keyboard.press('ControlOrMeta+End')
    const saved = draftSaved(page, '模型出错时继续写')
    await page.keyboard.type('模型出错时继续写。')
    await saved
  })

  await test.step('in another tab the admin fixes the address and keeps the saved key', async () => {
    const settings = await context.newPage()
    await settings.goto(page.url().replace(/\/works\/.*$/, '/settings/models'))
    await providerRow(settings).getByRole('button', { name: '编辑', exact: true }).click()
    const form = settings.locator('.n-modal')
    await expect(form.getByLabel('API Key', { exact: true })).toHaveAttribute('placeholder', /已保存 …0001，留空保持不变/)
    await form.getByLabel('服务地址', { exact: true }).fill(MODEL_URL)
    await form.getByRole('button', { name: '保存并测试' }).click()
    await expect(providerRow(settings)).toContainText(MODEL_URL)
    await checkConnection(settings)
    await expect(providerRow(settings)).toContainText('连接正常')
    expect(mock.chats.at(-1)?.key).toBe(MODEL_KEY)
    await settings.close()
  })

  await test.step('retrying the failed reply now works', async () => {
    mock.reply('可以叫《春日公园》。')
    await replies(page).last().getByRole('button', { name: '重试' }).click()
    await expect(replies(page).last()).toHaveAttribute('data-status', 'done')
    await expect(replies(page).last()).toContainText('可以叫《春日公园》。')
    expect(mock.lastPrompt()).toContain('给这篇文章起个标题')
  })
})

test('@fresh an accepted polish is recorded between two revisions and restoring the one before brings back text and images', async ({
  page,
}) => {
  test.setTimeout(90_000)
  await openWorkspace(page)
  await newWork(page)

  await test.step('a work with two paragraphs and two images', async () => {
    await page.getByLabel('标题', { exact: true }).fill(POLISH.title)
    await editorBody(page).click()
    await page.keyboard.type(POLISH.before)
    await page.keyboard.press('Enter')
    await page.keyboard.type('湖面很平静。')
    await editorBody(page).locator('p').first().click()
    await page.keyboard.press('End')
    await page.getByRole('button', { name: '图片', exact: true }).click()
    await page.locator('.n-modal input[type=file]').setInputFiles([
      { name: '花枝.png', mimeType: 'image/png', buffer: png([240, 150, 170]) },
      { name: '湖面.png', mimeType: 'image/png', buffer: png([70, 140, 210]) },
    ])
    await insertImages(page, 2)
    await captions(page).nth(0).fill(CAPTIONS[0]!)
    const saved = draftSaved(page, CAPTIONS[1]!)
    await captions(page).nth(1).fill(CAPTIONS[1]!)
    await saved
  })

  await test.step('polishing a selection shows a suggestion and leaves the text alone', async () => {
    await openAssistant(page)
    await selectParagraph(page)
    mock.reply(POLISH.after)
    await panel(page).getByRole('button', { name: '润色' }).click()
    const suggestion = panel(page).getByTestId('suggestion')
    await expect(suggestion).toBeVisible()
    await expect(suggestion.getByTestId('suggestion-diff')).toContainText('正盛')
    await expect(editorBody(page).locator('p').first()).toHaveText(POLISH.before)
    expect(mock.lastPrompt()).toContain(`作品标题：${POLISH.title}`)
    expect(mock.lastPrompt()).toContain(POLISH.before)
  })

  await test.step('accepting writes it between a revision before and one after', async () => {
    await panel(page).getByRole('button', { name: '采纳', exact: true }).click()
    await expect(page.getByText('已采纳，并记为新的修订')).toBeVisible()
    await expect(editorBody(page).locator('p').first()).toHaveText(POLISH.after)
    await expect(panel(page).getByTestId('suggestion')).toContainText('已采纳')
    expect(await captionValues(page)).toEqual(CAPTIONS)

    await page.getByRole('button', { name: '历史', exact: true }).click()
    const history = page.locator('.n-drawer')
    await expect(history.locator('[data-revision]').nth(0)).toContainText('采纳 AI 建议')
    await expect(history.locator('[data-revision]').nth(0)).not.toContainText('采纳 AI 建议前')
    await expect(history.locator('[data-revision]').nth(1)).toContainText('采纳 AI 建议前')
    await page.keyboard.press('Escape')
    await expect(history).toBeHidden()
  })

  await test.step('after moving an image, restoring the revision before brings back the text and the order', async () => {
    const moved = draftSaved(page, `"caption":"${CAPTIONS[1]}"`)
    await page.getByRole('button', { name: '下移图片' }).first().click()
    await expect.poll(() => captionValues(page)).toEqual([...CAPTIONS].reverse())
    await moved

    await page.getByRole('button', { name: '历史', exact: true }).click()
    await page.getByRole('button', { name: /采纳 AI 建议前/ }).click()
    await expect(page.locator('.n-modal').getByText(POLISH.before)).toBeVisible()
    await page.getByRole('button', { name: '恢复为当前版本' }).click()
    await expect(editorBody(page).locator('p').first()).toHaveText(POLISH.before)
    await expect.poll(() => captionValues(page)).toEqual(CAPTIONS)
    for (const image of await editorBody(page).locator('figure img').all()) {
      await expect.poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0)
    }
  })
})

test('@fresh a selection changed during generation is compared before accepting, and other chats are not held up', async ({
  page,
  context,
}) => {
  test.setTimeout(90_000)
  const workspaceId = await openWorkspace(page)
  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill('对照测试')
  await editorBody(page).click()
  const typed = draftSaved(page, '这句话写得有点啰嗦')
  await page.keyboard.type('这句话写得有点啰嗦需要润色。')
  await typed

  await openAssistant(page)
  await selectParagraph(page)
  mock.reply({ text: '这句话需要润色。', hold: true })
  await panel(page).getByRole('button', { name: '润色' }).click()
  await expect(replies(page).last()).toHaveAttribute('data-status', 'running')
  await expect(page.getByText('正在生成回复，可以继续编辑正文。')).toBeVisible()

  await test.step('the selected text is edited while the model is still writing', async () => {
    // Put the caret before the first character, then move it inside the selected text.
    await editorBody(page).locator('p').first().click({ position: { x: 1, y: 8 } })
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('ArrowRight')
    const edited = draftSaved(page, '这句真的话')
    await page.keyboard.type('真的')
    await edited
  })

  await test.step('another conversation is answered while this one is generating', async () => {
    const other = await context.newPage()
    await other.goto(`/w/${workspaceId}/assistant`)
    // The page opens the latest conversation, which is still generating; start another one.
    await expect(other.getByText('正在生成回复。')).toBeVisible()
    await expect(panel(other).getByRole('button', { name: '发送' })).toBeDisabled()
    await panel(other).getByRole('button', { name: '新对话', exact: true }).click()
    mock.reply('多用短句，少用形容词。')
    await ask(other, '怎样让句子更简洁？')
    await expect(replies(other).last()).toHaveAttribute('data-status', 'done')
    await expect(replies(other).last()).toContainText('多用短句，少用形容词。')
    await other.close()
    await expect(replies(page).last()).toHaveAttribute('data-status', 'running')
  })

  await test.step('accepting asks to compare the original, the current text and the suggestion', async () => {
    mock.release()
    await expect(panel(page).getByTestId('suggestion')).toBeVisible()
    await panel(page).getByRole('button', { name: '采纳', exact: true }).click()
    const dialog = page.getByTestId('compare-dialog')
    await expect(dialog).toBeVisible()
    await expect(dialog.getByTestId('compare-current')).toHaveText('这句真的话写得有点啰嗦需要润色。')
    await dialog.getByRole('button', { name: '用建议替换现在的内容' }).click()
    await expect(dialog).toBeHidden()
    await expect(editorBody(page).locator('p').first()).toHaveText('这句话需要润色。')
    await expect(page.getByText('已采纳，并记为新的修订')).toBeVisible()
  })
})

test('@fresh a draft written from a saved note cites it, is inserted on request and can be undone', async ({ page }) => {
  test.setTimeout(90_000)
  await openWorkspace(page)

  await test.step('save a note as a source', async () => {
    await nav(page, '资料')
    await page.getByRole('button', { name: '写笔记' }).click()
    await page.getByLabel('笔记标题').fill('樱花花期笔记')
    await page.getByLabel('笔记内容').fill('染井吉野樱的花期大约一周，满开后三四天开始落花。')
    await page.locator('.n-modal').getByRole('button', { name: '保存', exact: true }).click()
    // The new source opens in a drawer.
    await expect(page.getByTestId('source-drawer')).toContainText('满开后三四天开始落花')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('source-row').filter({ hasText: '樱花花期笔记' })).toBeVisible()
  })

  await newWork(page)
  await page.getByLabel('标题', { exact: true }).fill('樱花花期')
  await editorBody(page).click()
  const typed = draftSaved(page, '先写一句开头')
  await page.keyboard.type('先写一句开头。')
  await typed

  await test.step('pick the note and ask for a draft', async () => {
    await openAssistant(page)
    await panel(page).getByRole('button', { name: /^资料/ }).click()
    const picker = page.getByTestId('source-picker')
    await picker.locator('label').filter({ hasText: '樱花花期笔记' }).locator('.n-checkbox').click()
    await picker.getByRole('button', { name: '确定' }).click()
    await expect(panel(page).getByRole('button', { name: '资料（1）' })).toBeVisible()

    mock.reply('## 花期\n染井吉野樱的花期大约一周，满开后很快就会落花。')
    await panel(page).getByLabel('给 AI 的消息').fill('写一段介绍花期的短文')
    await panel(page).getByRole('button', { name: '初稿' }).click()
    const reply = replies(page).last()
    await expect(reply.getByTestId('suggestion')).toContainText('待插入的内容')
    await expect(reply.locator('.cited')).toContainText('[1] 樱花花期笔记')
    expect(mock.lastPrompt()).toContain('《樱花花期笔记》')
    expect(mock.lastPrompt()).toContain('染井吉野樱的花期大约一周，满开后三四天开始落花。')
    await expect(editorBody(page)).not.toContainText('很快就会落花')
  })

  await test.step('inserting adds a heading and a paragraph', async () => {
    await panel(page).getByRole('button', { name: '插入正文' }).click()
    await expect(page.getByText('已采纳，并记为新的修订')).toBeVisible()
    await expect(editorBody(page).locator('h2')).toHaveText('花期')
    await expect(editorBody(page)).toContainText('满开后很快就会落花')
  })

  await test.step('undoing the accept restores the text before', async () => {
    await panel(page).getByRole('button', { name: '撤销采纳' }).click()
    await expect(page.getByText('已撤销采纳，正文恢复为采纳前的内容（记为新的修订）')).toBeVisible()
    await expect(editorBody(page).locator('h2')).toHaveCount(0)
    await expect(editorBody(page)).toHaveText('先写一句开头。')
    await expect(panel(page).getByTestId('suggestion')).toContainText('已撤销')
  })
})

test('@fresh a service on the Anthropic protocol lists its models and answers when picked in the assistant', async ({
  page,
}) => {
  test.setTimeout(90_000)
  await openWorkspace(page)
  const claude = page.getByTestId('provider').filter({ hasText: 'Claude 写作' })

  await test.step('the admin adds the service, fetches its models and offers two of them', async () => {
    await openSettings(page)
    const form = await addModelService(page)
    await form.locator('.n-radio-button').filter({ hasText: 'Anthropic 协议' }).click()
    await form.getByLabel('名称', { exact: true }).fill('Claude 写作')
    await form.getByLabel('服务地址', { exact: true }).fill(`http://${MOCK_HOST}:${MOCK_PORT}`)

    // Without a key the service refuses to list its models, and the form says why.
    await form.getByRole('button', { name: '获取模型' }).click()
    await expect(form.getByText('这个服务需要 API Key，请先填写')).toBeVisible()

    await form.getByLabel('API Key', { exact: true }).fill(MODEL_KEY)
    await form.getByRole('button', { name: '获取模型' }).click()
    await expect(page.getByText(`找到 ${MOCK_MODELS.length} 个模型`)).toBeVisible()
    await expect(form.getByTestId('catalog-note')).toContainText(`服务提供 ${MOCK_MODELS.length} 个模型`)

    // Choose two one by one, searching the list as with a service that lists hundreds.
    await form.locator('.n-radio-button').filter({ hasText: '指定模型' }).click()
    const source = form.getByTestId('model-transfer').locator('.n-transfer-list--source')
    // The service's models come back sorted.
    await expect(source.locator('.n-transfer-list-item')).toHaveText([...MOCK_MODELS].sort())
    const search = source.getByPlaceholder('搜索模型')
    await search.fill('CLAUDE')
    await expect(source.locator('.n-transfer-list-item')).toHaveText(['mock-claude'])
    await source.locator('.n-transfer-list-item').click()
    await search.fill('mini')
    await source.locator('.n-transfer-list-item').filter({ hasText: 'mock-writer-mini' }).click()
    // The first model chosen becomes the service's default model.
    await expect(form.locator('.n-form-item').filter({ has: form.getByLabel('默认模型', { exact: true }) })).toContainText(
      'mock-claude',
    )

    await form.getByRole('button', { name: '保存并测试' }).click()
    await expect(claude).toContainText('Anthropic 协议')
    await expect(claude).toContainText('mock-writer-mini')
    await expect(claude).toContainText('连接正常')
    expect(mock.chats.at(-1)).toMatchObject({ protocol: 'anthropic', model: 'mock-claude', key: MODEL_KEY })
    // The workspace default is still the first service.
    await expect(providerRow(page)).toContainText('写作模型')
    await expect(providerRow(page)).toContainText('默认')
  })

  await test.step('editing the service shows every listed model again, the chosen ones still chosen', async () => {
    const saved = page.waitForResponse((r) => r.request().method() === 'GET' && r.url().endsWith('/models'))
    await claude.getByRole('button', { name: '编辑', exact: true }).click()
    const form = page.locator('.n-modal')
    expect((await saved).ok()).toBe(true)
    // The list read when the service was added is shown at once, without fetching it again.
    await expect(form.getByTestId('catalog-note')).toContainText(`服务提供 ${MOCK_MODELS.length} 个模型`)
    const transfer = form.getByTestId('model-transfer')
    await expect(transfer.locator('.n-transfer-list--source .n-transfer-list-item')).toHaveCount(MOCK_MODELS.length)
    const chosen = transfer.locator('.n-transfer-list--target .n-transfer-list-item')
    await expect(chosen).toHaveCount(2)
    await expect(chosen.filter({ hasText: 'mock-claude' })).toHaveCount(1)
    await expect(chosen.filter({ hasText: 'mock-writer-mini' })).toHaveCount(1)
    await form.getByRole('button', { name: '取消' }).click()
    await expect(form).toBeHidden()
  })

  await test.step('a member picks the other service in the assistant and it answers', async () => {
    await newWork(page)
    await page.getByLabel('标题', { exact: true }).fill('换个模型')
    await openAssistant(page)
    const picker = panel(page).getByLabel('回答使用的模型')
    await expect(picker).toContainText('mock-writer')
    await picker.click()
    const menu = page.locator('.n-base-select-menu')
    await expect(menu.locator('.n-base-select-group-header')).toHaveText(['写作模型', 'Claude 写作'])
    // 写作模型 offers every model the mock lists, so both services offer mock-claude: search, take the second.
    await page.keyboard.type('claude')
    const found = menu.locator('.n-base-select-option').filter({ hasText: /^mock-claude/ })
    await expect(found).toHaveCount(2)
    await found.last().click()
    await expect(picker).toContainText('mock-claude')

    mock.reply('换成 Claude 来回答。')
    await ask(page, '用一句话介绍你自己')
    await expect(replies(page).last()).toHaveAttribute('data-status', 'done')
    await expect(replies(page).last()).toContainText('换成 Claude 来回答。')
    expect(mock.generations().at(-1)).toMatchObject({ protocol: 'anthropic', model: 'mock-claude' })
    expect(mock.lastPrompt()).toContain('用一句话介绍你自己')
  })

  await test.step('the choice is remembered in this browser', async () => {
    await page.reload()
    await openAssistant(page)
    await expect(panel(page).getByLabel('回答使用的模型')).toContainText('mock-claude')
  })
})

test('@persisted the model key, AI revisions and conversations survive a container rebuild', async ({ page }) => {
  await openWorkspace(page)
  await openSettings(page)
  await expect(providerRow(page)).toContainText('密钥 …0001')
  await expect(providerRow(page)).not.toContainText('密钥无法解密')
  await checkConnection(page)
  await expect(providerRow(page)).toContainText('连接正常')
  expect(mock.chats.at(-1)?.key).toBe(MODEL_KEY)

  await nav(page, '作品')
  await page.locator(`[data-work-title="${POLISH.title}"]`).click()
  await expect(page.getByText('采纳 AI 建议前').first()).toBeVisible()
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  await openAssistant(page)
  await expect(panel(page).getByTestId('suggestion').first()).toContainText('已采纳')
})
