import { describe, expect, it } from 'vitest'

import { tabsFor } from './tabs'

describe('the parts of the log', () => {
  it('shows a member what happened, and an admin also who did what', () => {
    expect(tabsFor(false, 'user')).toEqual(['run'])
    expect(tabsFor(true, 'user')).toEqual(['run', 'operations'])
  })

  it('shows the technical log only to whoever runs the server', () => {
    expect(tabsFor(true, 'admin')).not.toContain('technical')
    expect(tabsFor(true, undefined)).not.toContain('technical')
    expect(tabsFor(true, 'superadmin')).toEqual(['run', 'operations', 'technical'])
  })
})
