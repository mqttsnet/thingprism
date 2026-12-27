import { expect, it } from 'vitest'

import { homePath, shortPath } from './path'

it.each([
  ['/Users/ann/code/shop', '~/code/shop'],
  ['/home/ann', '~'],
  ['C:\\Users\\Ann\\code', '~\\code'],
  ['D:\\brand-site', 'D:\\brand-site'],
  ['/srv/home/ann/x', '/srv/home/ann/x'],
  ['/Users', '/Users'],
])('shows %s as %s', (path, shown) => expect(homePath(path)).toBe(shown))

it('keeps the end of a long one', () => {
  expect(shortPath('/Users/ann/code/shop')).toBe('~/code/shop')
  expect(shortPath('/Users/ann/work/customers/2026/north/shop-backend')).toBe('…/north/shop-backend')
  expect(shortPath('D:\\work\\customers\\north\\shop-backend')).toBe('…\\north\\shop-backend')
})
