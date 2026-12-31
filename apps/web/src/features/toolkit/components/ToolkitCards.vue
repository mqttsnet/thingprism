<script setup lang="ts">
import { ref } from 'vue'

import { useVendors, type Provider } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { ToolkitItem } from '../api'
import { isOwned, originText } from '../kinds'
import { useToolkitActions } from '../useToolkitActions'
import ItemIcon from './ItemIcon.vue'
import ItemState from './ItemState.vue'

/** Rich card grid for skills, MCP servers and rules, with direct per-tool toggle chips. */
const props = defineProps<{
  items: readonly ToolkitItem[]
  tools: readonly Provider[]
  current: string | null
  editable: boolean
}>()
const emit = defineEmits<{ open: [id: string] }>()

const { providerIcon } = useVendors()
const actions = useToolkitActions()

const busyTest = ref<string | null>(null)
const busyEdit = ref<string | null>(null)
const busyBulk = ref<string | null>(null)

const isOn = (item: ToolkitItem, tool: Provider) => item.enabled_for.includes(tool.id)
const isFixed = (item: ToolkitItem, tool: Provider) => item.fixed_for.includes(tool.id)
const originOf = (item: ToolkitItem) => (item.builtin ? t('toolkit.origin.builtin') : originText(item.managed_by ?? item.source))
const enabledToolsCount = (item: ToolkitItem) => item.tools.filter((tool) => tool.enabled).length
const toggleableTools = (item: ToolkitItem) => props.tools.filter((tool) => !isFixed(item, tool))
const allToggleableOn = (item: ToolkitItem) => {
  const list = toggleableTools(item)
  return list.length > 0 && list.every((tool) => isOn(item, tool))
}

function chipTitle(item: ToolkitItem, tool: Provider): string {
  if (isFixed(item, tool)) return t('toolkit.markFixed', { tool: tool.name })
  return t(isOn(item, tool) ? 'toolkit.markOn' : 'toolkit.markOff', { tool: tool.name })
}

async function testItem(item: ToolkitItem) {
  busyTest.value = item.id
  await actions.test(item)
  busyTest.value = null
}

async function editItem(item: ToolkitItem) {
  busyEdit.value = item.id
  await actions.editRule(item)
  busyEdit.value = null
}

async function toggleAllFor(item: ToolkitItem) {
  busyBulk.value = item.id
  const ids = toggleableTools(item).map((tool) => tool.id)
  await actions.enableItemAll(item, ids, !allToggleableOn(item))
  busyBulk.value = null
}
</script>

<template>
  <ul class="cards">
    <li
      v-for="item in items"
      :key="item.id"
      class="card"
      :class="{ active: item.id === current, off: item.enabled_for.length === 0 }"
      @click="emit('open', item.id)"
    >
      <div class="head">
        <ItemIcon :item="item" />
        <div class="title-block">
          <b class="tp-strong tp-ellipsis">{{ item.name }}</b>
          <span class="tp-sub tp-ellipsis origin">
            {{ originOf(item) }}<template v-if="item.version"> · {{ item.version }}</template>
          </span>
        </div>
        <div class="status-slot">
          <ItemState v-if="item.status !== 'ok'" :item="item" />
          <span v-else-if="item.update_to" class="badge badge-info">{{ t('toolkit.updateShort', { version: item.update_to }) }}</span>
          <span v-else class="ratio tp-sub tp-number">
            <StatusDot :tone="item.enabled_for.length > 0 ? 'ok' : 'off'" />
            {{ item.enabled_for.length > 0 ? t('toolkit.enabledRatio', { on: item.enabled_for.length, total: tools.length }) : t('toolkit.notEnabled') }}
          </span>
        </div>
      </div>

      <p class="desc" :class="{ muted: !item.description }">{{ item.description || t('toolkit.noDescription') }}</p>

      <div
        v-if="item.kind === 'mcp' || item.scripts > 0 || !item.on_device"
        class="meta"
      >
        <span v-if="item.kind === 'mcp' && item.tools.length" class="chip">
          <Icon name="sliders" :size="12" />
          {{ t('toolkit.toolCount', { count: enabledToolsCount(item) }) }}
        </span>
        <span v-if="item.kind === 'mcp' && item.tokens" class="chip tp-number">
          ~{{ formatTokens(item.tokens) }} tokens
        </span>
        <span v-if="item.kind === 'mcp' && item.public" class="chip chip-accent">
          <Icon name="gate" :size="12" />
          {{ t('toolkit.gatewayBadge') }}
        </span>
        <span v-if="item.kind === 'mcp' && item.signed_in" class="chip chip-ok">
          <Icon name="key" :size="12" />
          {{ t('toolkit.signedIn') }}
        </span>
        <span v-if="item.scripts > 0" class="chip chip-warn">
          <Icon name="warn" :size="12" />
          {{ t('toolkit.scriptsShort', { count: item.scripts }) }}
        </span>
        <span v-if="!item.on_device" class="chip">
          <Icon name="team" :size="12" />
          {{ t('toolkit.origin.team') }}
        </span>
      </div>

      <div v-if="tools.length" class="tools-box" @click.stop>
        <div class="tools-head">
          <span class="tp-sub">{{ t('toolkit.forWhom') }}</span>
          <button
            v-if="editable && toggleableTools(item).length > 1"
            type="button"
            class="bulk-btn"
            :disabled="busyBulk === item.id"
            @click="toggleAllFor(item)"
          >
            {{ t(allToggleableOn(item) ? 'toolkit.disableAllTools' : 'toolkit.enableAllTools') }}
          </button>
        </div>
        <div class="tool-chips">
          <button
            v-for="tool in tools"
            :key="tool.id"
            type="button"
            class="tool-chip"
            :class="{ on: isOn(item, tool), fixed: isFixed(item, tool) }"
            :aria-pressed="isOn(item, tool)"
            :title="chipTitle(item, tool)"
            :disabled="!editable || isFixed(item, tool)"
            @click="actions.enable(item, tool.id, !isOn(item, tool))"
          >
            <Icon :name="providerIcon(tool.id)" :size="14" />
            <span class="tp-ellipsis">{{ tool.name }}</span>
            <Icon v-if="isOn(item, tool)" :name="isFixed(item, tool) ? 'lock' : 'check'" :size="12" class="chip-mark" />
          </button>
        </div>
      </div>

      <div class="foot" @click.stop>
        <div class="foot-actions">
          <UiButton v-if="editable && item.status === 'differs'" size="s" @click="actions.unify(item)">
            {{ t('toolkit.unify') }}
          </UiButton>
          <UiButton v-if="editable && item.update_to" size="s" @click="actions.upgrade([item])">
            {{ t('toolkit.updateTo', { version: item.update_to }) }}
          </UiButton>
          <UiButton v-if="editable && item.kind === 'mcp'" size="s" icon="radar" :loading="busyTest === item.id" @click="testItem(item)">
            {{ t('toolkit.test') }}
          </UiButton>
          <UiButton
            v-if="editable && item.kind === 'rule' && !isOwned(item)"
            size="s"
            icon="edit"
            :loading="busyEdit === item.id"
            @click="editItem(item)"
          >
            {{ t('toolkit.edit') }}
          </UiButton>
        </div>
        <UiButton size="s" kind="link" icon="next" @click="emit('open', item.id)">{{ t('common.details') }}</UiButton>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(308px, 100%), 1fr));
  gap: 12px;
  padding: 6px 2px 14px;
}

.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 15px 16px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  cursor: pointer;
  transition:
    border-color 0.16s,
    box-shadow 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 216px;
}

.card:hover {
  border-color: var(--tp-text-faint);
}

.card.active {
  border-color: var(--tp-secondary);
  box-shadow: var(--tp-raised-shadow);
}

.card.off {
  background: color-mix(in srgb, var(--tp-surface) 92%, var(--tp-soft));
}

.head {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}

.title-block {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.origin {
  font-size: 12px;
}

.status-slot {
  flex: none;
  padding-top: 2px;
}

.ratio {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  white-space: nowrap;
}

.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--tp-radius-s);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

.badge-info {
  background: color-mix(in srgb, var(--tp-info) 12%, transparent);
  color: var(--tp-info);
}

.desc {
  display: -webkit-box;
  overflow: hidden;
  min-height: 38px;
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  line-height: 1.48;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.desc.muted {
  color: var(--tp-text-faint);
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 12px;
}

.chip-ok {
  background: color-mix(in srgb, var(--tp-success) 12%, transparent);
  color: var(--tp-success);
}

.chip-warn {
  background: color-mix(in srgb, var(--tp-warning) 14%, transparent);
  color: var(--tp-warning);
}

.chip-accent {
  background: color-mix(in srgb, var(--tp-secondary) 12%, transparent);
  color: var(--tp-secondary);
}

.tools-box {
  display: grid;
  gap: 7px;
  padding-top: 10px;
  border-top: 1px solid var(--tp-border);
}

.tools-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
}

.bulk-btn {
  padding: 0;
  color: var(--tp-text-muted);
  font-size: 12px;
  cursor: pointer;
}

.bulk-btn:hover:not(:disabled) {
  color: var(--tp-text);
}

.bulk-btn:disabled {
  opacity: 0.5;
}

.tool-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tool-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 100%;
  height: 28px;
  padding: 0 9px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 12px;
  cursor: pointer;
  transition:
    background-color 0.14s,
    border-color 0.14s,
    color 0.14s;
}

.tool-chip:not(:disabled):hover {
  border-color: var(--tp-text-faint);
  color: var(--tp-text);
}

.tool-chip.on {
  border-color: color-mix(in srgb, var(--tp-success) 38%, transparent);
  background: color-mix(in srgb, var(--tp-success) 12%, transparent);
  color: var(--tp-success);
  font-weight: 550;
}

.tool-chip:disabled {
  cursor: default;
  opacity: 0.72;
}

.chip-mark {
  flex: none;
}

.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--tp-border);
}

.foot-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
