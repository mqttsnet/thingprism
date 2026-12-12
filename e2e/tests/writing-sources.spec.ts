import { expect, test, type Page } from '@playwright/test'

import { MOCK_HOST, MOCK_PORT, MockServices, SEARCH_URL } from './mock-services'
import { openWorkspace } from './support'

/**
 * Sources (M2): files and notes are kept with their text and excerpts; links to the local network
 * are refused (SSRF); a page that cannot be read keeps its summary and says why when it is opened
 * or read again; web search explains when it is not configured or fails, and works once set up.
 * Hosts under `.invalid` never resolve, so no test depends on the internet.
 */

const mock = new MockServices()
test.beforeAll(async () => {
  await mock.start()
})
test.afterAll(async () => {
  await mock.stop()
})

const INTERVIEW = '园艺师说：樱花喜欢阳光充足的地方。\n\n浇水不宜过多，雨季注意排水。\n'
const EXCERPT = '樱花喜欢阳光充足的地方'

const rows = (page: Page) => page.getByTestId('source-row')
const drawer = (page: Page) => page.getByTestId('source-drawer')

async function openSources(page: Page) {
  await page.getByRole('menuitem', { name: '资料', exact: true }).click()
  await expect(page.getByRole('heading', { name: '资料', level: 1 })).toBeVisible()
}

async function saveLink(page: Page, url: string) {
  await page.getByRole('button', { name: '保存网页' }).click()
  await page.getByLabel('网页链接').fill(url)
  await page.locator('.n-modal').getByRole('button', { name: '保存', exact: true }).click()
}

async function searchWeb(page: Page, query: string) {
  await page.locator('.n-tabs-tab').filter({ hasText: '联网搜索' }).click()
  const input = page.getByPlaceholder('输入搜索词')
  // The pane slides in when the tab changes. A value filled while it does was seen lost once (the
  // search then never ran): fill again until the field holds it.
  await expect(async () => {
    await input.fill(query)
    await expect(input).toHaveValue(query, { timeout: 1000 })
  }).toPass()
  await page.getByRole('button', { name: '搜索', exact: true }).click()
}

test('@fresh an uploaded file keeps its text and an excerpt', async ({ page }) => {
  await openWorkspace(page)
  await openSources(page)
  await page.locator('input[type=file]').setInputFiles({
    name: '采访记录.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(INTERVIEW, 'utf8'),
  })
  // The new source opens in a drawer.
  await expect(drawer(page).getByTestId('source-content')).toContainText('园艺师说')
  // Select the sentence inside the content, as a mouse selection would.
  await drawer(page)
    .getByTestId('source-content')
    .evaluate((element, text) => {
      const node = element.firstChild!
      const start = node.textContent!.indexOf(text)
      const range = document.createRange()
      range.setStart(node, start)
      range.setEnd(node, start + text.length)
      getSelection()!.removeAllRanges()
      getSelection()!.addRange(range)
      element.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }))
    }, EXCERPT)
  await drawer(page).getByPlaceholder('备注（可选）').fill('养护要点')
  await drawer(page).getByRole('button', { name: `摘录选中的 ${EXCERPT.length} 字` }).click()
  await expect(page.getByText('已摘录。AI 会优先读取摘录的段落')).toBeVisible()
  await expect(drawer(page).getByTestId('excerpt')).toContainText(EXCERPT)
  await expect(drawer(page).getByTestId('excerpt')).toContainText('备注：养护要点')
  await page.keyboard.press('Escape')
  await expect(drawer(page)).toBeHidden()
  const row = rows(page).filter({ hasText: '采访记录' })
  await expect(row).toContainText('采访记录.md')
  await expect(row).toContainText('1 条摘录')
})

test('@fresh links to this machine or the local network are refused and nothing is saved', async ({ page }) => {
  await openWorkspace(page)
  await openSources(page)
  const before = await rows(page).count()
  await page.getByRole('button', { name: '保存网页' }).click()
  const modal = page.locator('.n-modal')
  for (const url of [`http://${MOCK_HOST}:${MOCK_PORT}/page`, 'http://127.0.0.1:8736/api/health']) {
    await page.getByLabel('网页链接').fill(url)
    const refused = page.waitForResponse((r) => r.url().endsWith('/sources/links'))
    await modal.getByRole('button', { name: '保存', exact: true }).click()
    const response = await refused
    expect(response.status()).toBe(422)
    expect((await response.json()).error.code).toBe('url_not_public')
    await expect(page.getByText('只能读取公网上的网页，不能访问本机、内网或保留地址').first()).toBeVisible()
  }
  expect(mock.requests).not.toContain('GET /page')
  await modal.getByRole('button', { name: '取消' }).click()
  await expect(rows(page)).toHaveCount(before)
})

test('@fresh a page that cannot be read is saved anyway and says why when reopened', async ({ page }) => {
  await openWorkspace(page)
  await openSources(page)
  await saveLink(page, 'https://garden.example.invalid/sakura-care')
  await expect(page.getByText('已保存，但正文未能读取：找不到这个网站，请检查链接')).toBeVisible()
  await expect(drawer(page).getByTestId('fetch-error')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(drawer(page)).toBeHidden()
  const row = rows(page).filter({ hasText: 'garden.example.invalid' })
  await expect(row).toContainText('正文未读取')

  await row.click()
  await expect(drawer(page).getByTestId('fetch-error')).toContainText('正文未能读取：找不到这个网站，请检查链接')
  await drawer(page).getByRole('button', { name: '重新读取' }).click()
  await expect(page.getByText('重新读取失败：找不到这个网站，请检查链接。已保留原来的内容')).toBeVisible()
})

test('@fresh web search explains when it is not set up or fails, and saves a result as a source', async ({
  page,
  context,
}) => {
  test.setTimeout(60_000)
  const workspaceId = await openWorkspace(page)
  await openSources(page)

  await test.step('not configured', async () => {
    await searchWeb(page, '樱花 花期')
    await expect(page.getByTestId('search-error')).toContainText('还没有配置联网搜索')
    await expect(page.getByTestId('search-error')).toContainText('直接粘贴网页链接保存为资料')
  })

  await test.step('the admin sets up SearXNG in another tab', async () => {
    const settings = await context.newPage()
    await settings.goto(`/w/${workspaceId}/settings/search`)
    const card = settings.getByTestId('search-settings')
    await card.getByText('SearXNG', { exact: true }).click()
    await card.getByLabel('SearXNG 地址').fill(SEARCH_URL)
    await card.getByRole('button', { name: '保存', exact: true }).click()
    await expect(settings.getByText('已保存联网搜索设置')).toBeVisible()
    await settings.close()
  })

  await test.step('the search service fails', async () => {
    mock.searchStatus = 500
    await page.getByRole('button', { name: '搜索', exact: true }).click()
    await expect(page.getByTestId('search-error')).toContainText('也可以直接粘贴网页链接保存为资料')
    expect(mock.searches.at(-1)).toBe('樱花 花期')
  })

  await test.step('a working search result is saved with its summary', async () => {
    mock.searchStatus = 200
    mock.searchResults = [
      { title: '樱花花期预测', url: 'https://weather.example.invalid/sakura', content: '今年的樱花预计三月下旬开放。' },
    ]
    await page.getByRole('button', { name: '搜索', exact: true }).click()
    await expect(page.getByTestId('search-error')).toBeHidden()
    const result = page.getByTestId('search-result').filter({ hasText: '樱花花期预测' })
    await expect(result).toContainText('今年的樱花预计三月下旬开放。')
    await result.getByRole('button', { name: '保存为资料' }).click()
    await expect(page.getByText('已保存，但正文未能读取')).toBeVisible()
    await expect(drawer(page).getByTestId('source-content')).toHaveText('今年的樱花预计三月下旬开放。')
    await expect(drawer(page).getByTestId('fetch-error')).toContainText('下面是搜索结果里的摘要')
    await page.keyboard.press('Escape')
    await expect(drawer(page)).toBeHidden()
    await expect(result.getByRole('button', { name: '查看资料' })).toBeVisible()
  })
})

test('@persisted sources, excerpts and the search settings survive a container rebuild', async ({ page }) => {
  await openWorkspace(page)
  await openSources(page)
  const row = rows(page).filter({ hasText: '采访记录' })
  await expect(row).toContainText('1 条摘录')
  await row.click()
  await expect(drawer(page).getByTestId('excerpt')).toContainText(EXCERPT)
  await page.keyboard.press('Escape')

  mock.searchResults = [{ title: '樱花花期预测', url: 'https://weather.example.invalid/sakura', content: '摘要' }]
  await searchWeb(page, '樱花')
  await expect(
    page.getByTestId('search-result').filter({ hasText: '樱花花期预测' }).getByRole('button', { name: '查看资料' }),
  ).toBeVisible()
})
