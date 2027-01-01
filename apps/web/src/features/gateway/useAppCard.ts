import { usePools } from '@/features/pools/api'
import { labelText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import { facts, type CardMeter, type CardModel } from '@/shared/ui/card'

import type { GatewayApp, GatewayModel } from './api'
import { useGatewayActions } from './useGatewayActions'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    app: GatewayApp
    model: GatewayModel
  }
}

const left = (used: number, limit: number) => Math.max(0, Math.round(100 - (used / limit) * 100))

/** What a connected application's card shows: what it may still use, and with whose keys. */
export function useAppCard(about: () => { now: Date; editable: boolean }) {
  const pools = usePools()
  const actions = useGatewayActions()

  return (app: GatewayApp): CardModel => {
    const { now, editable } = about()
    const on = app.enabled ?? true
    const limit = (key: string, label: string, used: number, most: number | null | undefined): CardMeter[] =>
      most ? [{ key, label, value: left(used, most), note: t('gateway.card.ofLimit', { used: formatTokens(used), limit: formatTokens(most) }) }] : []
    const limits = [
      ...limit('day', t('gateway.card.leftToday'), app.used_tokens_today ?? 0, app.daily_token_limit),
      ...limit('month', t('gateway.card.leftMonth'), app.used_tokens, app.monthly_token_limit),
    ]
    const [tightest] = [...limits].sort((a, b) => (a.value ?? 100) - (b.value ?? 100))
    const note = app.expired ? t('gateway.appExpired') : !on ? t('gateway.appPaused') : app.last_used_at ? sinceText(app.last_used_at, now) : t('gateway.neverUsed')
    return {
      id: app.id,
      icon: app.icon,
      title: labelText(app.name),
      sub: app.key_hint,
      code: true,
      ring: on && !app.expired && tightest ? { left: tightest.value ?? 100, label: `${tightest.label} ${tightest.value}%` } : null,
      toggle: editable ? { on, label: t('gateway.appEnabled', { name: labelText(app.name) }), change: (enabled) => void actions.changeApp(app, { enabled }) } : undefined,
      blocks: [
        app.pool_gone && { type: 'note', text: t('gateway.poolGone') },
        limits.length ? { type: 'meters', items: limits } : null,
        app.monthly_token_limit ? null : { type: 'figure', label: t('gateway.thisMonth'), value: formatTokens(app.used_tokens), unit: 'token' },
        facts(
          !app.pool_gone && { icon: app.pool_id ? 'pool' : 'key', text: app.pool_id ? (pools.byId.value.get(app.pool_id)?.name ?? '…') : t('gateway.everyKey') },
          !!app.models && { icon: 'list', text: t('gateway.someModels') },
          !!app.mcp && { icon: 'mcp', text: 'MCP' },
          !!app.rpm_limit && { icon: 'clock', text: t('gateway.rpmBadge', { limit: app.rpm_limit }) },
          !!app.expires_at && !app.expired && { icon: 'clock', text: t('gateway.expiresOn', { date: app.expires_at.slice(0, 10) }) },
        ),
      ],
      state: { tone: app.expired ? 'warn' : on ? 'ok' : 'off', text: note },
      tone: app.expired || app.pool_gone ? 'warn' : on ? undefined : 'off',
      actions: editable ? [{ icon: 'trash', label: t('gateway.disconnect'), press: () => void actions.disconnect(app) }] : [],
    }
  }
}
