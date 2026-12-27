import type { Role } from '@/app/navigation'

import type { AnnouncementIn, AnnouncementScope, ManagedAnnouncement } from './api'

/** An announcement as its form holds it: moments in the reader's own time, one choice of who gets it. */
export interface AnnouncementForm {
  title: string
  body: string
  level: NonNullable<AnnouncementIn['level']>
  display: NonNullable<AnnouncementIn['display']>
  link: string
  link_label: string
  pinned: boolean
  starts: string
  ends: string
  audience: 'all' | 'role' | 'members'
  min_role: Role
  user_ids: string[]
}

export const blankForm = (): AnnouncementForm => ({
  title: '',
  body: '',
  level: 'info',
  display: 'panel',
  link: '',
  link_label: '',
  pinned: false,
  starts: '',
  ends: '',
  audience: 'all',
  min_role: 'member',
  user_ids: [],
})

/** What `<input type="datetime-local">` takes: `2026-12-28T09:30`, in the time of this computer. */
export function localMoment(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}
const moment = (value: string) => (value ? new Date(value).toISOString() : null)

export function formOf(item: ManagedAnnouncement): AnnouncementForm {
  const { title, body, level, display, link, link_label, pinned } = item
  return {
    ...{ title, body, level, display, link, link_label, pinned },
    // One that has begun keeps its beginning.
    starts: item.status === 'scheduled' ? localMoment(item.starts_at) : '',
    ends: localMoment(item.ends_at),
    audience: item.user_ids ? 'members' : item.min_role ? 'role' : 'all',
    min_role: item.min_role ?? 'member',
    user_ids: item.user_ids ?? [],
  }
}

export function payloadOf(form: AnnouncementForm, scope: AnnouncementScope): AnnouncementIn {
  const { body, level, display, pinned } = form
  const chosen = scope === 'workspace' ? form.audience : 'all'
  return {
    ...{ body, level, display, pinned },
    title: form.title.trim(),
    link: form.link.trim(),
    link_label: form.link_label.trim(),
    starts_at: moment(form.starts),
    ends_at: moment(form.ends),
    min_role: chosen === 'role' ? form.min_role : null,
    user_ids: chosen === 'members' ? form.user_ids : null,
  }
}

/** The same announcement, over from now on. */
export function endedNow(item: ManagedAnnouncement, now: Date): AnnouncementIn {
  const { title, body, level, display, link, link_label, pinned, starts_at, min_role, user_ids } = item
  return { title, body, level, display, link, link_label, pinned, starts_at, min_role, user_ids, ends_at: now.toISOString() }
}

/** A page of this app, or a complete web address; never `//host`. */
export const goodLink = (link: string) => !link.trim() || /^(\/(?!\/)\S*|https?:\/\/\S+)$/.test(link.trim())

/** The key of what is missing, or null when it can be published. */
export function missing(form: AnnouncementForm): 'needTitle' | 'badLink' | 'needMembers' | 'endsFirst' | null {
  if (!form.title.trim()) return 'needTitle'
  if (!goodLink(form.link)) return 'badLink'
  if (form.audience === 'members' && !form.user_ids.length) return 'needMembers'
  if (form.starts && form.ends && form.ends <= form.starts) return 'endsFirst'
  return null
}
