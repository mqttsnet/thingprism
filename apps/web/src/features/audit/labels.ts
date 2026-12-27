import type { Schemas } from '@/shared/api/client'
import { hasText, t } from '@/shared/i18n/text'

export type AuditEvent = Schemas['AuditEventOut']

/** What was done, in the interface language; the server's own words for an action not known here. */
export function actionText(event: Pick<AuditEvent, 'action' | 'action_label'>): string {
  const key = `audit.actions.${event.action.replace('.', '_')}`
  return hasText(key) ? t(key) : event.action_label
}

/** Values of an event worth a word: a role that changed, an address, how many. */
export function detailTexts(event: Pick<AuditEvent, 'details'>): string[] {
  const { from, to, role, count } = event.details as Record<string, unknown>
  const roleName = (value: unknown) => (typeof value === 'string' && hasText(`roles.${value}`) ? t(`roles.${value}`) : null)
  const [before, after, given] = [roleName(from), roleName(to), roleName(role)]
  return [
    ...(before && after ? [t('audit.changed', { from: before, to: after })] : []),
    ...(given ? [given] : []),
    ...(typeof count === 'number' ? [t('audit.count', { count })] : []),
  ]
}
