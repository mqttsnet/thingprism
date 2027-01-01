import { computed, onScopeDispose, reactive, ref, watch } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { t } from '@/shared/i18n/text'
import type { FilterGroup } from '@/shared/ui/FilterMenu.vue'

import type { ConversationSearch } from './api'

/** As many at a time. The server gives no more than MOST at once. */
export const STEP = 200
export const MOST = 5000
const WHILE_TYPING_MS = 200

export interface HistoryFilter {
  text: string
  tool: string
  device: string
  limit: number
}

export const searchOf = (filter: HistoryFilter): ConversationSearch => ({
  q: filter.text.trim() || undefined,
  provider: filter.tool || undefined,
  device_id: filter.device || undefined,
  limit: filter.limit,
})

/** What is looked for in 历史. It lives on the page: the menu is in its head, the field above the list. */
export function useHistoryFilter() {
  const filter = reactive<HistoryFilter>({ text: '', tool: '', device: '', limit: STEP })
  const devices = useDevices()
  const { providers, providerIcon } = useVendors()
  /** What is typed, once the next letter does not follow at once. */
  const settled = ref('')
  let waiting: ReturnType<typeof setTimeout> | undefined
  watch(
    () => filter.text,
    (text) => {
      clearTimeout(waiting)
      waiting = setTimeout(() => (settled.value = text), text ? WHILE_TYPING_MS : 0)
    },
  )
  onScopeDispose(() => clearTimeout(waiting))

  // Something else is looked for: again from the newest.
  watch([settled, () => filter.tool, () => filter.device], () => (filter.limit = STEP))

  const computers = computed(() => devices.data.value ?? [])
  const tools = computed(() => {
    const there = new Set(computers.value.flatMap((d) => d.tools.map((tool) => tool.provider)))
    return providers.value.filter((p) => p.use === 'work' && there.has(p.id))
  })
  const all = () => ({ value: '', label: t('common.all') })
  const groups = computed(() => {
    const some: FilterGroup[] = [
      {
        key: 'tool',
        label: t('windows.tool'),
        options: [all(), ...tools.value.map((p) => ({ value: p.id, label: p.name, icon: providerIcon(p.id) }))],
        value: filter.tool,
        rest: '',
        set: (value) => (filter.tool = value),
      },
      {
        key: 'device',
        label: t('windows.column.device'),
        options: [all(), ...computers.value.map((d) => ({ value: d.id, label: d.name }))],
        value: filter.device,
        rest: '',
        set: (value) => (filter.device = value),
      },
    ]
    return some.filter((group) => group.options.length > 2)
  })

  return {
    filter,
    groups,
    search: computed(() => searchOf({ ...filter, text: settled.value })),
    active: computed(() => !!(filter.text.trim() || filter.tool || filter.device)),
    clear: () => Object.assign(filter, { text: '', tool: '', device: '' }),
  }
}

export type HistoryFilterState = ReturnType<typeof useHistoryFilter>
