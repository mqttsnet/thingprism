import { computed, defineComponent, inject, provide, type ComputedRef, type InjectionKey } from 'vue'

import { t } from '../i18n/text'

/** What a row of a list is about. */
const ROW: InjectionKey<ComputedRef<string> | null> = Symbol('row')

/** For a row that is a component of its own; `null` where a new page begins, such as a dialog opened from a row. */
export function provideRow(name: (() => string) | null) {
  provide(ROW, name && computed(name))
}

/**
 * Around the buttons of one row. Twenty buttons called 停止 say nothing to somebody who hears them one
 * after the other: inside of this each also says what it stops. Nothing changes for the eye. A
 * `SettingRow` does it by itself.
 */
export const RowOf = defineComponent({
  name: 'RowOf',
  props: { name: { type: String, required: true } },
  setup(props, { slots }) {
    provideRow(() => props.name)
    return () => slots.default?.()
  },
})

/** The name of a button for a screen reader: its label, and the row it belongs to. */
export function useRowName() {
  const row = inject(ROW, null)
  return {
    row,
    named: (label: string) => (row?.value && !label.includes(row.value) ? t('ui.ofRow', { label, name: row.value }) : label),
  }
}
