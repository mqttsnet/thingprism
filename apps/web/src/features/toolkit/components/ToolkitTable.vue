<script setup lang="ts">
import { useVendors, type Provider } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Kind, ToolkitItem } from '../api'
import { originText } from '../kinds'
import { useToolkitActions } from '../useToolkitActions'
import ItemIcon from './ItemIcon.vue'
import ItemState from './ItemState.vue'

/** Entries down, tools across: a mark is on where a tool has the entry. */
const props = defineProps<{ kind: Kind; items: readonly ToolkitItem[]; tools: readonly Provider[]; current: string | null; editable: boolean }>()
const emit = defineEmits<{ open: [id: string] }>()
const actions = useToolkitActions()

const isOn = (item: ToolkitItem, tool: Provider) => item.enabled_for.includes(tool.id)
const isFixed = (item: ToolkitItem, tool: Provider) => item.fixed_for.includes(tool.id)
const allOn = (tool: Provider) => props.items.every((item) => isOn(item, tool))
const markText = (item: ToolkitItem, tool: Provider) => {
  if (isFixed(item, tool)) return t('toolkit.markFixed', { tool: tool.name })
  return t(isOn(item, tool) ? 'toolkit.markOn' : 'toolkit.markOff', { tool: tool.name })
}
const { providerIcon } = useVendors()
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th>{{ t(`toolkit.kind.${kind}`) }}</th>
        <th v-if="kind !== 'rule'" class="col-low">{{ t('toolkit.from') }}</th>
        <th class="col-mid"><span class="tp-visually-hidden">{{ t('toolkit.state') }}</span></th>
        <th v-for="tool in tools" :key="tool.id" class="mark">
          <button type="button" :disabled="!editable" :title="t('toolkit.column', { tool: tool.name })" :aria-label="t('toolkit.column', { tool: tool.name })" @click="actions.enableColumn(kind, tool, !allOn(tool))">
            <Icon :name="providerIcon(tool.id)" :size="17" />
          </button>
        </th>
        <th><span class="tp-visually-hidden">{{ t('common.details') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="item in items" :key="item.id" class="is-link" :class="{ 'is-current': item.id === current }" @click="emit('open', item.id)">
        <td>
          <button type="button" class="who" @click.stop="emit('open', item.id)">
            <ItemIcon :item="item" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ item.name }}</b>
              <span class="tp-sub tp-ellipsis">{{ item.description }}</span>
            </span>
          </button>
        </td>
        <td v-if="kind !== 'rule'" class="col-low tp-sub">
          {{ item.builtin ? t('toolkit.origin.builtin') : originText(item.managed_by ?? item.source) }}
          <div v-if="item.version">{{ item.version }}</div>
        </td>
        <td class="col-mid"><ItemState :item="item" /></td>
        <td v-for="tool in tools" :key="tool.id" class="mark" @click.stop>
          <button
            type="button"
            :aria-pressed="isOn(item, tool)"
            :aria-label="`${item.name}: ${markText(item, tool)}`"
            :title="markText(item, tool)"
            :disabled="!editable || isFixed(item, tool)"
            @click="actions.enable(item, tool.id, !isOn(item, tool))"
          >
            <Icon name="check" :size="16" />
          </button>
        </td>
        <td class="cell-actions">
          <div @click.stop>
            <RowOf :name="item.name">
              <UiButton v-if="editable && item.status === 'differs'" size="s" @click="actions.unify(item)">{{ t('toolkit.unify') }}</UiButton>
              <UiButton v-else-if="editable && item.update_to" size="s" @click="actions.upgrade([item])">{{ t('toolkit.updateTo', { version: item.update_to }) }}</UiButton>
              <IconButton v-else icon="next" :label="t('common.details')" @click="emit('open', item.id)" />
            </RowOf>
          </div>
        </td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.who {
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: 100%;
  text-align: left;
}

.words {
  display: grid;
  min-width: 0;
}

.mark {
  width: 44px;
  padding-right: 2px;
  padding-left: 2px;
}

tbody tr {
  content-visibility: auto;
  contain-intrinsic-size: auto 56px;
}

.mark button {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  margin: 0 auto;
  border-radius: var(--tp-radius-m);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    color 0.16s;
}

.mark button:not(:disabled):hover {
  background: var(--tp-soft-strong);
}

.mark button:not(:disabled):active {
  transform: scale(0.88);
  transition-duration: 0.06s;
}

/* A small dot where it is off, a tick where it is on. */
td.mark button {
  color: transparent;
}

td.mark button > *,
td.mark button::before {
  grid-area: 1 / 1;
}

td.mark button::before {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--tp-track);
  content: '';
}

td.mark button[aria-pressed='true'] {
  background: color-mix(in srgb, var(--tp-success) 13%, transparent);
  color: var(--tp-success);
}

td.mark button[aria-pressed='true']::before {
  background: none;
}

td.mark button:disabled {
  cursor: default;
}
</style>
