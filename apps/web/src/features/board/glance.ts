import { t } from '@/shared/i18n/text'

import type { Choices } from './choices'
import { AUTO, type BoardContent, type BoardGlance } from './content'
import { accountOf, standingOf } from './surface/figures'

/** What stands beside the tray icon: of the account in use, or of the first. */
export function glanceOf(content: BoardContent, chosen: Choices['glance'], now: Date): BoardGlance {
  const account = accountOf(content, AUTO)
  const standing = account && standingOf(account, content.low, now)
  return {
    ...chosen,
    percent: standing?.left == null ? null : Math.round(standing.left),
    low: !!standing && standing.level !== 'plain',
    // Where hovering shows nothing of ours, the system's own small text says it.
    tooltip: account && standing ? t('board.tooltip', { name: account.name, left: standing.value + standing.unit }) : 'ThingPrism',
  }
}
