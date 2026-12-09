import { expect, test, type Page } from '@playwright/test'

import { ADMIN, mock } from '../tests/support'

/**
 * The screenshots in the README (docs/images/screenshots/). Run with `make screenshots`, which starts
 * a throwaway personal-mode stack with the stand-in platform sites (scripts/screenshots.sh). The data
 * below is made up; nothing comes from a real account.
 */

const OUT = '../docs/images/screenshots'
const OWNER = '林小满'
const WORKSPACE = '小满内容工作室'

async function api<T>(page: Page, method: 'GET' | 'POST', path: string, data?: unknown): Promise<T> {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'tp_csrf')?.value ?? ''
  const response = await page.request.fetch(path, {
    method,
    headers: { 'X-CSRF-Token': csrf, ...(Buffer.isBuffer(data) ? { 'content-type': 'application/octet-stream' } : {}) },
    data: data as never,
  })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

/** A soft abstract picture drawn in the page: two colours, a few circles. */
async function picture(page: Page, from: string, to: string, seed: number): Promise<Buffer> {
  const data = await page.evaluate(
    ([a, b, s]) => {
      const canvas = document.createElement('canvas')
      canvas.width = 1080
      canvas.height = 1440
      const g = canvas.getContext('2d')!
      const fill = g.createLinearGradient(0, 0, 1080, 1440)
      fill.addColorStop(0, a as string)
      fill.addColorStop(1, b as string)
      g.fillStyle = fill
      g.fillRect(0, 0, 1080, 1440)
      let n = s as number
      const next = () => ((n = (n * 9301 + 49297) % 233280) / 233280)
      for (let i = 0; i < 7; i++) {
        g.beginPath()
        g.arc(next() * 1080, next() * 1440, 80 + next() * 260, 0, Math.PI * 2)
        g.fillStyle = `rgba(255, 255, 255, ${0.08 + next() * 0.18})`
        g.fill()
      }
      return canvas.toDataURL('image/png').split(',')[1]!
    },
    [from, to, seed] as const,
  )
  return Buffer.from(data, 'base64')
}

interface Seeded {
  workspaceId: string
  works: { id: string; master: string; variants: Record<string, string> }[]
  accounts: Record<string, string>
}

const WORKS = [
  {
    title: '春日露营装备清单',
    paragraphs: [
      '第一次露营不用一次买齐。先把睡得好、吃得热、照得亮这三件事解决，其余的可以慢慢添。',
      '帐篷选双层、好搭的就够了；睡袋看舒适温标，春天夜里比想象中冷。',
      '最后别忘了垃圾袋：带走的比带来的多，才算一次好露营。',
    ],
    colors: [
      ['#A8E6CF', '#3D9970'],
      ['#FFD3B6', '#FF8C69'],
    ],
    platforms: ['xiaohongshu', 'douyin'],
  },
  {
    title: '上海周末咖啡地图',
    paragraphs: [
      '从武康路走到愚园路，一下午能喝三家。每家只点招牌，留着肚子给下一家。',
      '工作日人少，周末建议十点前到。带上一本书，窗边的位置值得等。',
    ],
    colors: [
      ['#E0C3A5', '#8B5E3C'],
      ['#F6E7D8', '#C08552'],
    ],
    platforms: ['xiaohongshu', 'kuaishou'],
  },
  {
    title: '小户型收纳十个小技巧',
    paragraphs: [
      '收纳的关键不是买盒子，是先减少东西。每样东西都有固定的家，用完放回去。',
      '门后、床底、柜顶是三块常被忘掉的空间，换上合适的收纳件，能多出一个衣柜。',
    ],
    colors: [
      ['#D4E4F7', '#5B8DB8'],
      ['#FDF6E3', '#E3B04B'],
    ],
    platforms: ['xiaohongshu', 'kuaishou'],
  },
  {
    title: '零失败戚风蛋糕',
    paragraphs: [
      '戚风的成败在蛋白：打到提起打蛋器有小弯钩，翻拌时从底部捞起，别画圈。',
      '出炉后立刻倒扣放凉，蛋糕才不会回缩。第一次做，六寸模具最容易成功。',
    ],
    colors: [
      ['#FFF1C1', '#F4A259'],
      ['#FDE2E4', '#E07A8F'],
    ],
    platforms: ['xiaohongshu', 'douyin'],
  },
  {
    title: '二手相机怎么挑',
    paragraphs: ['买二手相机先看快门次数和传感器，再看外观。当面交易时带一张存储卡，拍几张对着白墙的照片。'],
    colors: [['#CFD8DC', '#455A64']],
    platforms: ['xianyu'],
  },
]

const ACCOUNTS = [
  ['小红书', '生活研究所', 'xhs_life01', '生活、主号'],
  ['小红书', '周末去哪儿', 'xhs_weekend', '探店'],
  ['抖音', '小满的厨房', 'dy_kitchen', '美食'],
  ['抖音', '城市漫游', 'dy_citywalk', '探店'],
  ['快手', '家居好物社', 'ks_home', '家居'],
  ['闲鱼', '闲置交换站', 'xy_swap', '二手'],
]

async function seed(page: Page): Promise<Seeded> {
  const workspaceId = new URL(page.url()).pathname.split('/')[2]!
  const base = `/api/workspaces/${workspaceId}`

  const works: Seeded['works'] = []
  let seedNo = 1
  for (const w of WORKS) {
    const images = []
    for (const [i, [from, to]] of w.colors.entries()) {
      const bytes = await picture(page, from!, to!, seedNo++)
      images.push(await api<{ id: string }>(page, 'POST', `${base}/assets?filename=${encodeURIComponent(`${w.title}-${i + 1}.png`)}`, bytes))
    }
    const work = await api<{ id: string; documents: { id: string }[] }>(page, 'POST', `${base}/works`, { title: w.title })
    const content = [
      { type: 'paragraph', content: [{ type: 'text', text: w.paragraphs[0] }] },
      ...images.map((image) => ({ type: 'figure', attrs: { assetId: image.id, caption: '' } })),
      ...w.paragraphs.slice(1).map((text) => ({ type: 'paragraph', content: [{ type: 'text', text }] })),
    ]
    const master = work.documents[0]!.id
    await api(page, 'POST', `${base}/documents/${master}/revisions`, {
      title: w.title,
      body: { type: 'doc', content },
      reason: 'save',
      draft_version: 1,
    })
    const withVariants = await api<{ documents: { id: string; kind: string; platform: string | null }[] }>(
      page,
      'POST',
      `${base}/works/${work.id}/variants`,
      { platforms: w.platforms },
    )
    const variants = Object.fromEntries(
      withVariants.documents.filter((d) => d.kind === 'variant').map((d) => [d.platform!, d.id] as const),
    )
    // 抖音 and 快手 versions start as videos; these posts are pictures with text.
    for (const platform of ['douyin', 'kuaishou']) {
      const id = variants[platform]
      if (!id) continue
      const draft = await api<{ version: number; title: string; body: unknown; cover_asset_id: string | null; fields: object }>(
        page,
        'GET',
        `${base}/documents/${id}/draft`,
      )
      await api(page, 'POST', `${base}/documents/${id}/revisions`, {
        title: draft.title,
        body: draft.body,
        cover_asset_id: draft.cover_asset_id,
        fields: { ...draft.fields, format: 'gallery' },
        reason: 'save',
        draft_version: draft.version,
      })
    }
    works.push({ id: work.id, master, variants })
  }

  await api(page, 'POST', `${base}/sources/notes`, {
    title: '露营清单读者留言',
    text: '读者最常问：睡袋温标怎么选、营地有没有电、雨天怎么办。下一篇可以专门写雨天露营。',
  })
  await api(page, 'POST', `${base}/sources/notes`, {
    title: '咖啡店营业时间',
    text: '武康路两家周一休息；愚园路那家周末九点开门。',
  })

  const imported = await api<{ created: { id: string; name: string; platform: string }[] }>(page, 'POST', `${base}/accounts/import`, {
    accounts: ACCOUNTS.map(([platform, name, uid, tags]) => ({
      platform: { 小红书: 'xiaohongshu', 抖音: 'douyin', 快手: 'kuaishou', 闲鱼: 'xianyu' }[platform!],
      name,
      platform_uid: uid,
      tags: tags!.split('、'),
    })),
  })
  const accounts = Object.fromEntries(imported.created.map((a) => [a.name, a.id]))

  // The stand-in sites count every browser as signed in, except 闲鱼: a login check then finds the
  // accounts logged in, and the 闲鱼 one still needs a person.
  for (const platform of ['xiaohongshu', 'douyin', 'kuaishou']) await mock('login', { platform })
  // The built-in runner comes online a few seconds after the workspace is made.
  await expect
    .poll(async () => (await api<{ online: boolean }[]>(page, 'GET', `${base}/runners`)).some((r) => r.online), { timeout: 60_000 })
    .toBe(true)
  const checks = await api<{ skipped: unknown[] }>(page, 'POST', `${base}/accounts/batch`, {
    account_ids: Object.values(accounts),
    change: { action: 'check_login' },
  })
  expect(checks.skipped).toEqual([])
  await expect
    .poll(
      async () =>
        (await api<{ checking: boolean; status: string }[]>(page, 'GET', `${base}/accounts`)).filter(
          (a) => !a.checking && a.status === 'active',
        ).length,
      { timeout: 120_000 },
    )
    .toBe(5)

  // Two posts go out now, three wait for the next days.
  const publish = (key: string, variant: string, account: string, startAt?: Date) =>
    api(page, 'POST', `${base}/publish`, {
      request_key: `readme-${key}`,
      items: [{ variant_id: variant, account_ids: [accounts[account]] }],
      start_at: startAt?.toISOString() ?? null,
    })
  await publish('camping', works[0]!.variants.xiaohongshu!, '生活研究所')
  await publish('coffee', works[1]!.variants.xiaohongshu!, '周末去哪儿')
  const day = (days: number, hour: number, minute = 0) => {
    const d = new Date()
    d.setDate(d.getDate() + days)
    d.setHours(hour, minute, 0, 0)
    return d
  }
  await publish('storage', works[2]!.variants.xiaohongshu!, '生活研究所', day(1, 9, 30))
  await publish('chiffon', works[3]!.variants.douyin!, '小满的厨房', day(1, 18))
  await publish('storage-ks', works[2]!.variants.kuaishou!, '家居好物社', day(2, 20))
  await expect
    .poll(
      async () =>
        (await api<{ total: number }>(page, 'GET', `${base}/publish/jobs?status=succeeded&limit=1`)).total,
      { timeout: 180_000 },
    )
    .toBe(2)

  return { workspaceId, works, accounts }
}

async function shot(page: Page, name: string) {
  // Let charts, images and the latest counts settle.
  await page.waitForLoadState('networkidle')
  await page.waitForTimeout(800)
  await page.screenshot({ path: `${OUT}/${name}.png` })
}

test('README screenshots', async ({ page }) => {
  test.setTimeout(600_000)
  await mock('reset')

  await page.goto('/')
  await page.locator('input[name=setup_token]').fill(process.env.E2E_SETUP_TOKEN!)
  await page.locator('input[name=email]').fill(ADMIN.email)
  await page.locator('input[name=display_name]').fill(OWNER)
  await page.locator('input[name=password]').fill(ADMIN.password)
  await page.locator('input[name=workspace_name]').fill(WORKSPACE)
  await page.getByRole('button', { name: '创建并进入' }).click()
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)

  const { workspaceId, works } = await seed(page)

  // A workspace in use has put the 开始使用 checklist away.
  await page.evaluate((id) => localStorage.setItem(`thingprism.setup.hidden.${id}`, '1'), workspaceId)
  await page.goto(`/w/${workspaceId}`)
  await expect(page.getByTestId('attention')).toContainText('需要登录')
  await expect(page.getByTestId('publish-upcoming')).toContainText('明天')
  await shot(page, 'workbench')

  await page.goto(`/w/${workspaceId}/works/${works[0]!.id}/edit`)
  await expect(page.locator('.tp-editor')).toContainText('第一次露营')
  await shot(page, 'editor')

  await page.goto(`/w/${workspaceId}/works/${works[0]!.id}/variants/${works[0]!.variants.xiaohongshu}`)
  await expect(page.getByTestId('variant-publish')).toBeVisible()
  await shot(page, 'variant')

  await page.goto(`/w/${workspaceId}/accounts`)
  await page.getByTestId('view-list').click()
  await expect(page.locator('[data-testid=account-row]')).toHaveCount(6)
  await shot(page, 'accounts')

  await page.goto(`/w/${workspaceId}/publish/calendar`)
  await shot(page, 'calendar')
})
