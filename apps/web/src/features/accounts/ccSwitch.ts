import { useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { useDevices, type Device } from '@/features/devices/api'
import { ownComputers, readyDevices } from '@/features/devices/rights'
import type { Schemas } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'

import { useAccountApi } from './api'

type Found = Schemas['CcSwitchFound']
export type Service = Schemas['CcSwitchService']
export type LeftOut = Schemas['CcSwitchSkipped']

/** What CC Switch has on one computer. */
export interface Place {
  device: Pick<Device, 'id' | 'name'>
  services: Service[]
  leftOut: LeftOut[]
}

/**
 * The services with an API key that CC Switch has on one's own computers. They are asked while `open`; one that has
 * no CC Switch, does not answer or is of an earlier version has nothing to offer, which is no error.
 */
export function useCcSwitch(open: Ref<boolean>) {
  const api = useAccountApi()
  const devices = useDevices()
  const ready = computed(() => readyDevices(ownComputers(devices.data.value ?? []), 'manage'))
  const query = useQuery({
    queryKey: ['cc-switch', computed(() => ready.value.map((d) => d.id))],
    queryFn: async (): Promise<Place[]> => {
      const asked = ready.value.map(async (device) => placeOf(device, await api.lookIntoCcSwitch(device.id).catch(() => null)))
      return (await Promise.all(asked)).filter((place) => place !== null)
    },
    enabled: () => open.value && ready.value.length > 0,
    gcTime: 0,
    retry: false,
  })
  const places = computed(() => query.data.value ?? [])
  const count = computed(() => places.value.reduce((sum, place) => sum + place.services.length, 0))
  return { places, count }
}

function placeOf(device: Device, found: Found | null): Place | null {
  if (!found?.found || !(found.services.length || found.left_out.length)) return null
  return { device: { id: device.id, name: device.name }, services: found.services, leftOut: found.left_out }
}

/** The key of a service on this page: the rows of CC Switch that it stands for. */
export const serviceKey = (place: Place, service: Service) => `${place.device.id} ${service.rows.join(' ')}`

/** What was chosen, by computer: for each the rows to ask for. */
export function chosenRows(places: readonly Place[], left: ReadonlySet<string>): { device: string; rows: string[]; count: number }[] {
  return places
    .map((place) => {
      const taken = place.services.filter((s) => !s.known && !left.has(serviceKey(place, s)))
      return { device: place.device.id, rows: taken.flatMap((s) => s.rows), count: taken.length }
    })
    .filter((each) => each.rows.length > 0)
}

/** Each reason once, with the names it is about. */
export function byReason(leftOut: readonly LeftOut[]): { reason: string; names: string[] }[] {
  const found = new Map<string, string[]>()
  for (const { name, reason } of leftOut) {
    const text = reasonText(reason)
    const names = found.get(text) ?? []
    if (name && !names.includes(name)) names.push(name)
    found.set(text, names)
  }
  return [...found].map(([reason, names]) => ({ reason, names }))
}
