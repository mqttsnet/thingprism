import { describe, expect, it } from 'vitest'

import { blankForm, endedNow, formOf, goodLink, localMoment, missing, payloadOf } from './announcementForm'
import type { ManagedAnnouncement } from './api'

const item = (fields: Partial<ManagedAnnouncement> = {}): ManagedAnnouncement => ({
  id: 'a',
  scope: 'workspace',
  title: '停机维护',
  body: '',
  level: 'warning',
  display: 'banner',
  link: '',
  link_label: '',
  pinned: true,
  starts_at: '2026-12-28T10:00:00Z',
  ends_at: null,
  author_name: '小南',
  read: true,
  status: 'active',
  min_role: null,
  user_ids: null,
  audience_label: '',
  read_count: 0,
  created_at: '2026-12-28T10:00:00Z',
  updated_at: '2026-12-28T10:00:00Z',
  ...fields,
})

describe('the form of an announcement', () => {
  it('shows and sends moments in the time of this computer', () => {
    const moment = '2026-12-28T10:00:00.000Z'
    expect(new Date(localMoment(moment)).toISOString()).toBe(moment)
    expect(localMoment(null)).toBe('')
    const form = formOf(item({ status: 'scheduled', ends_at: moment }))
    expect(payloadOf(form, 'workspace')).toMatchObject({ starts_at: moment, ends_at: moment })
  })

  it('keeps the beginning of one that is shown already', () => {
    expect(formOf(item()).starts).toBe('')
    expect(payloadOf(formOf(item()), 'workspace').starts_at).toBeNull() // the server keeps it
  })

  it('goes to whom it says', () => {
    const form = { ...blankForm(), title: ' x ', audience: 'members' as const, user_ids: ['u'], min_role: 'admin' as const }
    expect(payloadOf(form, 'workspace')).toMatchObject({ title: 'x', user_ids: ['u'], min_role: null })
    expect(payloadOf({ ...form, audience: 'role' }, 'workspace')).toMatchObject({ user_ids: null, min_role: 'admin' })
    expect(payloadOf(form, 'system')).toMatchObject({ user_ids: null, min_role: null }) // everybody on this server
    expect(formOf(item({ min_role: 'admin' })).audience).toBe('role')
    expect(formOf(item({ user_ids: ['u'] })).audience).toBe('members')
  })

  it('says what is missing', () => {
    const form = { ...blankForm(), title: 'x' }
    expect(missing(blankForm())).toBe('needTitle')
    expect(missing(form)).toBeNull()
    expect(missing({ ...form, link: '//evil.example' })).toBe('badLink')
    expect(missing({ ...form, audience: 'members' })).toBe('needMembers')
    expect(missing({ ...form, starts: '2026-12-28T10:00', ends: '2026-12-28T09:00' })).toBe('endsFirst')
    expect(['', '/w/1/overview', 'https://example.com/a'].every(goodLink)).toBe(true)
    expect(['javascript:alert(1)', 'example.com', '//x'].some(goodLink)).toBe(false)
  })

  it('ends one without changing the rest', () => {
    const now = new Date('2026-12-29T00:00:00Z')
    expect(endedNow(item(), now)).toMatchObject({ title: '停机维护', starts_at: '2026-12-28T10:00:00Z', ends_at: now.toISOString(), pinned: true })
  })
})
