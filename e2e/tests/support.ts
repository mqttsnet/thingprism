import { deflateSync, inflateRawSync } from 'node:zlib'

import { test as base, expect, type Locator, type Page, type Response } from '@playwright/test'

export { expect }

/**
 * New notifications show as toasts under the header for a few seconds. They come with the next
 * poll, at no fixed point in a test, and may cover what a test is about to click: close them first,
 * as a person would. Pages opened with `browser.newContext()` call this themselves.
 */
export async function closeToasts(page: Page) {
  await page.addLocatorHandler(page.locator('.n-notification').first(), async () => {
    for (const close of await page.locator('.n-notification .n-notification__close').all()) {
      await close.click().catch(() => undefined)
    }
  })
}

/** `test` with every page closing toasts that get in the way. */
export const test = base.extend({
  page: async ({ page }, use) => {
    await closeToasts(page)
    await use(page)
  },
})

export const ADMIN = { email: 'admin@e2e.test', name: 'E2E Admin', password: 'e2e-password-123' }
/** Joins through an invitation link in the publishing tests. */
export const OPERATOR = { email: 'operator@e2e.test', name: 'E2E Operator', password: 'e2e-operator-123' }
export const WORKSPACE = 'E2E 工作区'
export const DATABASE = process.env.E2E_DATABASE ?? 'sqlite'

export const MOCK_PLATFORMS = process.env.E2E_MOCK_PLATFORMS ?? 'http://127.0.0.1:9100'

interface MockState {
  posts: Record<string, { title: string; text: string; files: string[] }[]>
  logged_in: Record<string, boolean>
}

/** Read or steer the stand-in platform sites (tools/mock-platforms): state, reset, mode, login, logout. */
export async function mock(action: string, body: Record<string, unknown> = {}): Promise<MockState> {
  const response = await fetch(`${MOCK_PLATFORMS}/_mock/${action}`, {
    method: action === 'state' ? 'GET' : 'POST',
    ...(action === 'state' ? {} : { body: JSON.stringify(body), headers: { 'content-type': 'application/json' } }),
  })
  expect(response.ok, `mock ${action}`).toBe(true)
  return (await response.json()) as MockState
}

export async function login(page: Page, password = ADMIN.password) {
  await page.locator('input[name=email]').fill(ADMIN.email)
  await page.locator('input[name=password]').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
}

/** Log in from the start page and return the workspace ID. */
export async function openWorkspace(page: Page): Promise<string> {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await login(page)
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}$/)
  return new URL(page.url()).pathname.split('/')[2]!
}

/** Resolves when the editor has saved a draft whose request contains ``text``. */
export function draftSaved(page: Page, text: string): Promise<Response> {
  return page.waitForResponse(
    (r) =>
      r.request().method() === 'PUT' && /\/draft$/.test(new URL(r.url()).pathname) && r.ok() && !!r.request().postData()?.includes(text),
  )
}

export const editorBody = (page: Page) => page.locator('.tp-editor')
export const captions = (page: Page) => page.getByLabel('图注', { exact: true })

/** Open a page from the side navigation. */
export async function nav(page: Page, label: string) {
  await page.getByRole('menuitem', { name: label, exact: true }).click()
}

/** Run an action from the sidebar's 新建 menu. */
export async function createFromMenu(page: Page, label: string) {
  await page.getByRole('button', { name: '新建', exact: true }).click()
  await page.locator('.n-dropdown-option').filter({ hasText: label }).click()
}

/** Create a work from the 新建 menu and wait for the editor. */
export async function newWork(page: Page) {
  await createFromMenu(page, '新建作品')
  await expect(page).toHaveURL(/\/works\/[0-9a-f-]{36}\/edit$/)
  await expect(editorBody(page)).toBeVisible()
}

/** Open an AI model service form: 使用其他服务 on the first visit, 添加模型服务 afterwards. */
export async function addModelService(page: Page) {
  const first = page.getByRole('button', { name: '使用其他服务' })
  if (await first.isVisible()) await first.click()
  else await page.getByRole('button', { name: '添加模型服务' }).click()
  return page.locator('.n-modal')
}

/**
 * Type a new entry into a Naive UI select that accepts its own values (models, topics) and press
 * Enter. Its text input stays hidden until the select is opened, so open it first.
 */
export async function addToSelect(scope: Locator | Page, label: string, value: string) {
  await openSelect(scope, label)
  const input = scope.getByLabel(label, { exact: true })
  await input.fill(value)
  await input.press('Enter')
}

/** Open a Naive UI select by the label of its input. */
export async function openSelect(scope: Locator | Page, label: string) {
  await scope
    .getByLabel(label, { exact: true })
    .locator('xpath=ancestor::*[contains(concat(" ", @class, " "), " n-base-selection ")][1]')
    .click()
}

/**
 * Insert the images picked in the 图片 dialog. Focus goes back to the body text in steps after
 * that (the dialog returns it when it closes and again when its closing animation ends, the
 * editor one frame later), so wait for the dialog to be gone: a caption typed before then can
 * end up in the body text instead.
 */
export async function insertImages(page: Page, count: number) {
  await page.getByRole('button', { name: `插入 ${count} 张图片` }).click()
  await expect(page.locator('.n-modal')).toBeHidden()
  await expect(editorBody(page)).toBeFocused()
  await expect(captions(page)).toHaveCount(count)
}

export async function captionValues(page: Page): Promise<string[]> {
  return captions(page).evaluateAll((inputs) => inputs.map((i) => (i as HTMLInputElement).value))
}

// ---------------------------------------------------------------- images

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
  return c >>> 0
})

function crc32(bytes: Buffer): number {
  let crc = 0xffffffff
  for (const byte of bytes) crc = CRC_TABLE[(crc ^ byte) & 0xff]! ^ (crc >>> 8)
  return (crc ^ 0xffffffff) >>> 0
}

function chunk(type: string, data: Buffer): Buffer {
  const length = Buffer.alloc(4)
  length.writeUInt32BE(data.length)
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data])
  const crc = Buffer.alloc(4)
  crc.writeUInt32BE(crc32(body))
  return Buffer.concat([length, body, crc])
}

/** A solid-colour PNG, so each test image has its own bytes. */
export function png(rgb: [number, number, number], width = 64, height = 40): Buffer {
  const header = Buffer.alloc(13)
  header.writeUInt32BE(width, 0)
  header.writeUInt32BE(height, 4)
  header.set([8, 2, 0, 0, 0], 8) // 8-bit RGB
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(width * 3, Buffer.from(rgb))])
  const pixels = Buffer.concat(Array.from({ length: height }, () => row))
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(pixels)),
    chunk('IEND', Buffer.alloc(0)),
  ])
}

// ---------------------------------------------------------------- zip

/** Entries of a zip archive by name, in archive order (stored or deflated entries only). */
export function unzip(archive: Buffer): Map<string, Buffer> {
  const end = archive.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]))
  expect(end, 'zip end of central directory').toBeGreaterThanOrEqual(0)
  const count = archive.readUInt16LE(end + 10)
  let offset = archive.readUInt32LE(end + 16)
  const entries = new Map<string, Buffer>()
  for (let i = 0; i < count; i++) {
    const method = archive.readUInt16LE(offset + 10)
    const size = archive.readUInt32LE(offset + 20)
    const nameLength = archive.readUInt16LE(offset + 28)
    const extraLength = archive.readUInt16LE(offset + 30)
    const commentLength = archive.readUInt16LE(offset + 32)
    const local = archive.readUInt32LE(offset + 42)
    const name = archive.subarray(offset + 46, offset + 46 + nameLength).toString('utf8')
    const start = local + 30 + archive.readUInt16LE(local + 26) + archive.readUInt16LE(local + 28)
    const data = archive.subarray(start, start + size)
    entries.set(name, method === 8 ? inflateRawSync(data) : Buffer.from(data))
    offset += 46 + nameLength + extraLength + commentLength
  }
  return entries
}
