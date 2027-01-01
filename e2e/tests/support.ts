import { randomBytes } from 'node:crypto'
import { join } from 'node:path'

import { type Page, test as base, expect } from '@playwright/test'

import { StandIns } from '../stand-ins'
import { Api } from './api'
import { OfficialTools, OtherComputer } from './official-tools'

export { expect }
export type { StandIns }

/** Sets up the server in first-start.spec.ts and is its super admin. */
export const ADMIN = { email: 'admin@e2e.test', name: 'E2E 管理员', password: 'e2e-password-123' }
export const WORKSPACE = 'E2E 工作区'
export const DATABASE = process.env.E2E_DATABASE ?? 'sqlite'

export interface User {
  email: string
  name: string
  password: string
}

export interface Person extends User {
  /** Their own workspace, `/workspaces/<id>` in the API and `/w/<id>` in the browser. */
  workspace: string
  api: Api
}

interface PerTest {
  /** Somebody new with an empty workspace of their own, already signed in on `page`. */
  owner: Person
  /** `desk` as the owner's own computer, connected to their workspace: official tools run there. Only a
   * super admin may start anything on the server's own computer. */
  computer: { id: string; tools: OfficialTools }
  /** A user nobody has signed in as. */
  newUser: (name?: string) => Promise<User>
}

interface PerWorker {
  standIns: StandIns
  tools: OfficialTools
  /** A computer of somebody's own, not connected to anything yet. */
  desk: OtherComputer
  /** The super admin, through the API. */
  admin: Api
}

export const test = base.extend<PerTest, PerWorker>({
  /** A card at the upper right may appear at any moment and lie over what a test wants to press: it is
   * put away first, as a person would. */
  page: async ({ page }, use) => {
    await page.addLocatorHandler(page.getByRole('alertdialog'), async (card) => card.first().getByRole('button').last().click())
    await use(page)
  },
  standIns: [
    // eslint-disable-next-line no-empty-pattern
    async ({}, use) => {
      const standIns = await new StandIns().start()
      await use(standIns)
      await standIns.stop()
    },
    { scope: 'worker', auto: true },
  ],
  tools: [
    // eslint-disable-next-line no-empty-pattern
    async ({}, use) => {
      await use(new OfficialTools(process.env.E2E_SHARED ?? '/shared'))
    },
    { scope: 'worker' },
  ],
  desk: [
    // eslint-disable-next-line no-empty-pattern
    async ({}, use) => {
      await use(new OtherComputer(join(process.env.E2E_SHARED ?? '/shared', 'computer')))
    },
    { scope: 'worker' },
  ],
  admin: [
    async ({ playwright }, use) => {
      const request = await playwright.request.newContext({ baseURL: process.env.E2E_BASE_URL })
      const api = new Api(request)
      await api.post('/auth/login', { email: ADMIN.email, password: ADMIN.password })
      await use(api)
      await request.dispose()
    },
    { scope: 'worker' },
  ],
  computer: async ({ owner, desk }, use) => {
    const id = await desk.connect(owner)
    await use({ id, tools: desk.tools })
    await owner.api.call('DELETE', `/workspaces/${owner.workspace}/devices/${id}`).catch(() => undefined)
  },
  newUser: async ({ admin }, use) => {
    await use(async (name = 'E2E 用户') => {
      const user = { email: `user-${randomBytes(4).toString('hex')}@e2e.test`, name, password: 'e2e-user-pass-1' }
      await admin.post('/admin/users', { email: user.email, display_name: user.name, password: user.password })
      return user
    })
  },
  owner: async ({ page, newUser }, use) => {
    await use(await signInQuietly(page, await newUser()))
  },
})

/** Signs in without the form, which tests/sign-in.spec.ts is about. */
export async function signInQuietly(page: Page, user: User): Promise<Person> {
  const api = new Api(page.context().request)
  await api.post('/auth/login', { email: user.email, password: user.password })
  const [workspace] = await api.get<{ id: string }[]>('/workspaces')
  return { ...user, workspace: workspace!.id, api }
}

/** Opens a page of the person's workspace, such as `accounts` or `settings/about`. */
export async function open(page: Page, person: Person, path: string) {
  await page.goto(`/w/${person.workspace}/${path}`)
}

export async function fillSignIn(page: Page, user: { email: string; password: string }) {
  await page.locator('input[name=email]').fill(user.email)
  await page.locator('input[name=password]').fill(user.password)
  await page.locator('button[type=submit]').click()
}

/** The open dialog. Only one is open at a time. */
export const dialog = (page: Page) => page.getByRole('dialog')

/** Choose a model: the field opens a list of its own, outside the dialog. */
export async function chooseModel(page: Page, field: string, name: string) {
  await dialog(page).getByRole('button', { name: field, exact: true }).click()
  await page.getByRole('option', { name, exact: true }).click()
}

/** Choose an option from the app's combobox. Its listbox opens outside the dialog. */
export async function chooseOption(page: Page, field: string, option: string) {
  await dialog(page).getByRole('combobox', { name: field, exact: true }).click()
  await page.getByRole('listbox', { name: field, exact: true }).getByText(option, { exact: true }).click()
}

/** The short message at the foot of the page that says what an action did. */
export const said = (page: Page, text: string | RegExp) =>
  expect(page.getByRole('status').or(page.getByRole('alert')).filter({ hasText: text }).first()).toBeVisible()
