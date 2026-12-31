import { useVendors } from '@/features/accounts/vendors'
import { useAccountColors } from '@/features/accounts/colors'
import type { Schemas } from '@/shared/api/client'
import { labelText, lineText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import type { NoticeFace, Tint } from '@/shared/ui/notices'

import type { Announcement, Category, NotificationItem } from './api'
import { detailOf, titleOf } from './texts'
import type { Todo } from './todo'

export type Card = Schemas['Card']
export type CardAction = Schemas['CardAction']
export type CardDo = CardAction['do']

interface Sign {
  icon: string
  tint: Tint
}

/** What a kind of notification is about, for those that have no logo of their own. */
export const SIGNS: Record<Category, Sign> = {
  waiting: { icon: 'run', tint: 'wait' },
  finished: { icon: 'check', tint: 'good' },
  quota_low: { icon: 'chart', tint: 'wait' },
  quota_back: { icon: 'clock', tint: 'good' },
  account_switched: { icon: 'swap', tint: 'info' },
  all_used_up: { icon: 'pool', tint: 'bad' },
  sign_in_needed: { icon: 'key', tint: 'wait' },
  proxy_problem: { icon: 'globe', tint: 'bad' },
  computer_lost: { icon: 'pc', tint: 'bad' },
  temporary_window: { icon: 'folder', tint: 'wait' },
  member_limit: { icon: 'chart', tint: 'wait' },
  accounts_exported: { icon: 'key', tint: 'wait' },
  member_joined: { icon: 'users', tint: 'info' },
  membership: { icon: 'team', tint: 'info' },
  your_sign_in: { icon: 'lock', tint: 'wait' },
  announcement: { icon: 'file', tint: 'info' },
  system_update: { icon: 'up2', tint: 'info' },
}

const TODO_SIGNS: Record<Todo['kind'], Sign> = {
  waiting: SIGNS.waiting,
  switch: SIGNS.quota_low,
  proxy: SIGNS.proxy_problem,
  sign_in: SIGNS.sign_in_needed,
  moved: { icon: 'laptop', tint: 'info' },
  seat: { icon: 'users', tint: 'wait' },
  sync: { icon: 'cloud', tint: 'wait' },
  expiring: { icon: 'clock', tint: 'wait' },
}

/** These are about a logo: the account's vendor says more at a glance than any sign. */
const WITH_LOGO: ReadonlySet<Card['kind']> = new Set(['window', 'account'])

export interface FaceOptions {
  now: Date
  /** It will stand there for hours, where nothing counts down. */
  stays?: boolean
}

/** How notifications, to-dos and announcements look: the words of the server's card, in the reader's language. */
export function useFaces() {
  const { providerById, vendorIcon, vendorLabel } = useVendors()
  const colorOf = useAccountColors()

  function face(card: Card, sign: Sign, { now, stays }: FaceOptions): NoticeFace {
    const vendorId = card.provider ? providerById.value.get(card.provider)?.vendor_id : undefined
    const logo = vendorId && WITH_LOGO.has(card.kind) ? vendorIcon(vendorId) : undefined
    const title = card.name ? labelText(card.name) : t(`notifications.own.${card.kind}`)
    const vendor = vendorId ? vendorLabel(vendorId) : ''
    const whose = WITH_LOGO.has(card.kind)
      ? // An account may be called as its vendor; once is enough.
        [card.account, vendor].filter((name) => name && name !== title).join(' · ')
      : card.name && t(`notifications.about.${card.kind}`)
    return {
      title,
      whose: whose || undefined,
      text: lineText(card.line, now, { stays }),
      ...(logo ? { icon: logo, dot: card.color ? colorOf(card.color) : undefined } : sign),
      left: card.left,
    }
  }

  return {
    ofNotification: (item: NotificationItem, options: FaceOptions): NoticeFace =>
      item.card
        ? face(item.card, SIGNS[item.category], options)
        : // From before there were cards: the whole sentence, and what stood below it.
          { title: titleOf(item), text: detailOf(item) || undefined, ...SIGNS[item.category] },
    ofTodo: (item: Todo, options: FaceOptions): NoticeFace => face(item.card, TODO_SIGNS[item.kind], options),
    ofAnnouncement: (item: Announcement): NoticeFace => ({
      title: item.title,
      whose: item.scope === 'system' ? t('notifications.systemAnnouncement') : item.author_name || t('notifications.announcements'),
      text: shorten(item.body) || undefined,
      ...SIGNS.announcement,
    }),
    ofCard: face,
  }
}

const SHORT = 120
const shorten = (text: string) => (text.length > SHORT ? `${text.slice(0, SHORT)}…` : text)

/** What a button says. */
export const actionText = ({ do: what, name }: CardAction): string => t(`notifications.do.${what}`, { name: name ?? '' })
