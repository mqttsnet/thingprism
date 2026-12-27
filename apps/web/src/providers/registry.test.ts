import { describe, expect, it } from 'vitest'

import { vendor, vendorPanels } from './registry'

const vendorFiles = import.meta.glob<string>('./*/**/*.{ts,vue}', { eager: true, query: '?raw', import: 'default' })
const sharedFiles = import.meta.glob<string>(
  ['../{app,features,shared}/**/*.{ts,vue}', '!../**/*.test.ts', '!../shared/api/generated/**'],
  { eager: true, query: '?raw', import: 'default' },
)

const folderOf = (path: string) => /^\.\/([^/]+)\//.exec(path)![1]!
const folders = [...new Set(Object.keys(vendorFiles).map(folderOf))]
const importsOf = (code: string) => [...code.matchAll(/(?:from|import)\s*\(?\s*['"]([^'"]+)['"]/g)].map((m) => m[1]!)

describe('vendors', () => {
  it('stay apart: no vendor imports another', () => {
    const wrong = Object.entries(vendorFiles).flatMap(([path, code]) =>
      importsOf(code)
        .filter((target) => folders.some((other) => other !== folderOf(path) && target.includes(`/${other}`)))
        .map((target) => `${path} imports ${target}`),
    )
    expect(wrong).toEqual([])
  })

  it('are not named outside their folders', () => {
    const wrong = Object.entries(sharedFiles).flatMap(([path, code]) =>
      folders.filter((id) => new RegExp(`['"\`]${id}['"\`]`).test(code)).map((id) => `${path} names ${id}`),
    )
    expect(wrong).toEqual([])
  })

  it('are found by the id of their folder', () => {
    for (const id of folders) expect(vendor(id).id).toBe(id)
  })

  it('are optional: an unknown vendor adds nothing', () => {
    expect(vendor('somebody-new').signInHints).toBeUndefined()
    expect(vendor(null).paste).toBeUndefined()
    expect(vendorPanels('somebody-new', ['x'])).toEqual([])
  })
})
