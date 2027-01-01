import { useVendors } from '@/features/accounts/vendors'
import { useWindowForm } from '@/features/instances/windowForm'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { facts, type CardModel } from '@/shared/ui/card'

import type { Device } from './api'
import { deviceIcon } from './icon'
import { may } from './rights'
import { useDeviceActions } from './useDeviceActions'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    computer: Device
  }
}

const TINT = '#2F9BD8'

/** What a computer's card shows: whether it is on, the tools on it, and what waits there. */
export function useDeviceCard(about: () => { now: Date; waiting: ReadonlyMap<string, number>; editable: boolean }) {
  const actions = useDeviceActions()
  const form = useWindowForm()
  const { providerName, providerIcon } = useVendors()

  function toolsOf(device: Device) {
    return [...new Set(device.tools.map((tool) => tool.provider))].map((id) => {
      const versions = device.tools.filter((tool) => tool.provider === id && tool.version).map((tool) => tool.version)
      return { key: id, icon: providerIcon(id) ?? 'run', label: [providerName(id), ...new Set(versions)].join(' ') }
    })
  }

  return (device: Device): CardModel => {
    const { now, waiting, editable } = about()
    const waits = waiting.get(device.id) ?? 0
    const tools = toolsOf(device)
    return {
      id: device.id,
      icon: deviceIcon(device),
      tint: TINT,
      title: device.name,
      sub: device.os ?? undefined,
      badges: device.is_this ? [{ text: t('devices.thisOne') }] : [],
      blocks: [
        device.problem ? { type: 'note', text: reasonText(device.problem) } : null,
        tools.length ? { type: 'logos', items: tools, text: t('devices.card.tools', { count: tools.length }) } : null,
        facts(
          waits > 0 && { icon: 'bell', text: t('devices.waiting', { count: waits }), warn: true },
          !!device.accounts && { icon: 'users', text: t('accounts.accountsCount', { count: device.accounts }) },
        ),
      ],
      state: device.online
        ? { tone: device.problem ? 'warn' : 'ok', text: t('devices.online') }
        : { tone: 'off', text: device.last_seen_at ? t('devices.offlineSince', { when: sinceText(device.last_seen_at, now) }) : t('devices.offline') },
      tone: !device.online ? 'off' : device.problem || waits ? 'warn' : undefined,
      actions:
        editable && device.online
          ? [
              !device.container && may(device, 'run') && { icon: 'plus', label: t('terminal.newWindow'), kind: 'main', press: () => form.createOn(device.id) },
              may(device, 'manage') && { icon: 'refresh', label: t('devices.scan'), press: () => void actions.scan(device) },
            ]
          : [],
    }
  }
}
