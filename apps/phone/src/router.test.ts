import { describe, expect, it } from 'vitest'

import { phonePath } from '@/app/phoneApp'

import { router } from './router'

/** Paths the web app and notification links send to the phone app (see @/app/phoneApp). */
const WEB_LINKS = [
  '/w/ws1',
  '/w/ws1/works',
  '/w/ws1/works/abc/edit',
  '/w/ws1/publish',
  '/w/ws1/publish?job=j1',
  '/w/ws1/accounts',
  '/w/ws1/accounts?account=a1',
  '/w/ws1/agent',
  '/w/ws1/agent/t1',
  '/w/ws1/notifications',
  '/w/ws1/insights',
  '/w/ws1/settings/security',
  '/w/ws1/settings/notifications',
  '/w/ws1/settings/phone',
  '/w/-/settings/about',
]

describe('phone routes', () => {
  it('have a page for every link the web app sends here', () => {
    for (const link of WEB_LINKS) {
      const path = phonePath(link)
      expect(path, link).not.toBeNull()
      const resolved = router.resolve(path!)
      expect(resolved.matched.at(-1)?.path, link).not.toBe('/:pathMatch(.*)*')
    }
  })

  it('put each page in the tab its path starts with', () => {
    const tabs = ['home', 'works', 'jobs', 'accounts', 'me']
    const pages = router
      .getRoutes()
      .filter((r) => r.components?.default && !r.meta.public && r.path !== '/' && !r.path.includes('pathMatch'))
      .map((r) => r.path)
    for (const path of pages) expect(tabs, path).toContain(path.split('/')[1])
  })

  it('keeps sign-in and pairing outside the tabs and public', () => {
    expect(router.resolve('/login').meta.public).toBe(true)
    expect(router.resolve('/pair?code=x').meta.public).toBe(true)
    expect(router.resolve('/works/1').meta.public).toBeUndefined()
  })
})
