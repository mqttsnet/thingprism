import { t } from '../i18n/text'
import type { FilterGroup } from './FilterMenu.vue'

/** What fits at a glance needs no search and no filters: the bar above a list stands there for more than this. */
export const FEW = 5

export type ListView = 'cards' | 'rows'

/** Cards or rows, as the first choice in a list's menu. A matter of taste: it does not mark the menu. */
export const viewGroup = (value: ListView, set: (value: ListView) => void): FilterGroup => ({
  key: 'view',
  label: t('ui.viewMode'),
  value,
  rest: 'cards',
  taste: true,
  set: (v) => set(v as ListView),
  options: [
    { value: 'cards', label: t('ui.cards'), icon: 'cards' },
    { value: 'rows', label: t('ui.rows'), icon: 'rows' },
  ],
})
