import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

/**
 * A misspelt `var(--tp-…)` or `tp-…` class fails nowhere: the browser leaves the colour out. So every one
 * that is used has to be made somewhere.
 */
const root = join(import.meta.dirname, '../..')
const files = readdirSync(root, { recursive: true, encoding: 'utf8' }).filter((name) => /\.(vue|css|ts)$/.test(name) && !name.endsWith('.test.ts'))

const every = (text: string, pattern: RegExp) => [...text.matchAll(pattern)].map((m) => m[1]!)
const all = files.map((name) => readFileSync(join(root, name), 'utf8')).join('\n')

describe('names in styles', () => {
  it('has a definition for every variable', () => {
    const made = new Set([...every(all, /['"\s;{](--tp-[a-z0-9-]+)['"]?\s*:/g), ...every(all, /setProperty\(\s*['"`](--tp-[a-z0-9-]+)/g)])
    // `--tp-hue-${n}` and the like are made one by one from a number.
    const families = [...new Set(every(all, /[`'"](--tp-[a-z0-9-]+-)\$\{/g))]
    const lost = every(all, /var\((--tp-[a-z0-9-]+)\s*\)/g).filter((name) => !made.has(name) && !families.some((f) => name.startsWith(f)))
    expect([...new Set(lost)]).toEqual([])
  })

  it('leaves -webkit-backdrop-filter to the build', () => {
    // Beside `backdrop-filter` in one rule the build keeps only the old name, and Chromium shows no glass.
    const twice = files.filter((name) => !name.endsWith('.ts') && readFileSync(join(root, name), 'utf8').includes('-webkit-backdrop-filter'))
    expect(twice).toEqual([])
  })

  it('has a rule for every shared class', () => {
    const made = new Set(every(all, /\.(tp-[a-z-]+)/g))
    const lost = every(all, /class="([^"]*)"/g).flatMap((list) => list.split(/\s+/)).filter((name) => /^tp-[a-z-]+$/.test(name) && !made.has(name))
    expect([...new Set(lost)]).toEqual([])
  })
})
