<script setup lang="ts">
import { ref } from 'vue'

import BrandLogo from '@/app/BrandLogo.vue'
import { useVendors, type Provider } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import CardGrid from '@/shared/ui/card/CardGrid.vue'
import { facts, type CardModel } from '@/shared/ui/card/types'
import Icon from '@/shared/ui/Icon.vue'

import type { ToolkitItem } from '../api'
import { iconOf, isOwned, originText, TONES } from '../kinds'
import { useToolkitActions } from '../useToolkitActions'

/** Skills, MCP servers and rules as cards, with a chip for each tool that can have them. */
const props = defineProps<{
  items: readonly ToolkitItem[]
  tools: readonly Provider[]
  current: string | null
  editable: boolean
}>()
const emit = defineEmits<{ open: [id: string] }>()

const { providerIcon, providerName } = useVendors()
const actions = useToolkitActions()

const TINT = '#8A6CF0'
/** What is being done: `<what> <id>`. */
const busy = ref<string | null>(null)
async function during(what: string, item: ToolkitItem, work: () => Promise<unknown>) {
  busy.value = `${what} ${item.id}`
  await work()
  busy.value = null
}

/** With more tools than this only their logos stand on the card. */
const NAMED = 3

const isOn = (item: ToolkitItem, tool: Provider) => item.enabled_for.includes(tool.id)
const isFixed = (item: ToolkitItem, tool: Provider) => item.fixed_for.includes(tool.id)
const originOf = (item: ToolkitItem) => (item.builtin ? t('toolkit.origin.builtin') : originText(item.managed_by ?? item.source))
const toggleableTools = (item: ToolkitItem) => props.tools.filter((tool) => !isFixed(item, tool))
const allToggleableOn = (item: ToolkitItem) => {
  const list = toggleableTools(item)
  return list.length > 0 && list.every((tool) => isOn(item, tool))
}

function chipTitle(item: ToolkitItem, tool: Provider): string {
  if (isFixed(item, tool)) return t('toolkit.markFixed', { tool: tool.name })
  return t(isOn(item, tool) ? 'toolkit.markOn' : 'toolkit.markOff', { tool: tool.name })
}

const toggleAll = (item: ToolkitItem) =>
  during('all', item, () =>
    actions.enableItemAll(
      item,
      toggleableTools(item).map((tool) => tool.id),
      !allToggleableOn(item),
    ),
  )

function card(item: ToolkitItem): CardModel {
  const mcp = item.kind === 'mcp'
  const used = item.enabled_for.length
  return {
    id: item.id,
    icon: iconOf(item),
    tint: TINT,
    title: item.name,
    sub: [originOf(item), item.version].filter(Boolean).join(' · '),
    badges: item.update_to ? [{ text: t('toolkit.card.update'), kind: 'new' }] : [],
    blocks: [
      item.description ? { type: 'words', text: item.description } : null,
      facts(
        mcp && item.tools.length > 0 && { icon: 'sliders', text: t('toolkit.toolCount', { count: item.tools.filter((tool) => tool.enabled).length }) },
        mcp && !!item.tokens && { icon: 'chart', text: `~${formatTokens(item.tokens)} tokens` },
        mcp && item.public && { icon: 'gate', text: t('toolkit.gatewayBadge') },
        mcp && item.signed_in && { icon: 'key', text: t('toolkit.signedIn') },
        item.scripts > 0 && { icon: 'warn', text: t('toolkit.scriptsShort', { count: item.scripts }), warn: true },
        !item.on_device && { icon: 'team', text: t('toolkit.origin.team') },
      ),
      props.tools.length ? { type: 'slot', name: 'tools' } : null,
    ],
    state:
      item.status === 'ok'
        ? { tone: used ? 'ok' : 'off', text: used ? t('toolkit.card.usedBy', { count: used }) : t('toolkit.card.unused') }
        : { tone: TONES[item.status], text: item.status === 'differs' ? t('toolkit.differs', { tool: providerName(item.differs_in) }) : t(`toolkit.status.${item.status}`), title: reasonText(item.status_reason) || undefined },
    tone: item.status !== 'ok' ? 'warn' : used ? undefined : 'off',
    actions: props.editable
      ? [
          item.status === 'differs' && { icon: 'check', label: t('toolkit.unify'), kind: 'main', press: () => void actions.unify(item) },
          !!item.update_to && { icon: 'refresh', label: t('toolkit.updateTo', { version: item.update_to }), kind: 'main', press: () => void actions.upgrade([item]) },
          item.kind === 'rule' && !isOwned(item) && { icon: 'edit', label: t('toolkit.edit'), loading: busy.value === `edit ${item.id}`, press: () => void during('edit', item, () => actions.editRule(item)) },
          mcp && { icon: 'radar', label: t('toolkit.test'), loading: busy.value === `test ${item.id}`, press: () => void during('test', item, () => actions.test(item)) },
        ]
      : [],
  }
}
</script>

<template>
  <CardGrid :items="items" :card="card" :current="current" opens @open="(item) => emit('open', item.id)">
    <template #face="{ item, model }"><BrandLogo v-if="item.builtin" mark-only :height="22" /><Icon v-else :name="model.icon" :size="22" /></template>
    <template #block-tools="{ item }">
      <div class="tools" @click.stop>
        <button
          v-for="tool in tools"
          :key="tool.id"
          type="button"
          class="tool"
          :aria-pressed="isOn(item, tool)"
          :title="chipTitle(item, tool)"
          :disabled="!editable || isFixed(item, tool)"
          @click="actions.enable(item, tool.id, !isOn(item, tool))"
        >
          <Icon :name="providerIcon(tool.id)" :size="14" />
          <span :class="tools.length > NAMED ? 'tp-visually-hidden' : 'tp-ellipsis'">{{ tool.name }}</span>
          <Icon v-if="isOn(item, tool)" :name="isFixed(item, tool) ? 'lock' : 'check'" :size="12" class="mark" />
        </button>
        <button v-if="editable && toggleableTools(item).length > 2" type="button" class="all" :disabled="busy === `all ${item.id}`" @click="toggleAll(item)">
          {{ t(allToggleableOn(item) ? 'toolkit.disableAllTools' : 'toolkit.enableAllTools') }}
        </button>
      </div>
    </template>
  </CardGrid>
</template>

<style scoped>
.tools {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tool {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 100%;
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--tp-text) 5.5%, transparent);
  color: var(--tp-text-muted);
  font-size: 12px;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.14s,
    color 0.14s;
}

.tool:not(:disabled):hover {
  background: color-mix(in srgb, var(--tp-text) 10%, transparent);
  color: var(--tp-text);
}

.tool:not(:disabled):active {
  transform: scale(0.95);
  transition-duration: 0.06s;
}

.tool[aria-pressed='true'] {
  background: color-mix(in srgb, var(--tp-tint-good) 16%, transparent);
  color: var(--tp-text);
}

.tool:disabled {
  cursor: default;
  opacity: 0.72;
}

.mark {
  flex: none;
  color: var(--tp-success);
}

.all {
  padding: 0 4px;
  color: var(--tp-text-muted);
  font-size: 12px;
}

.all:hover:not(:disabled) {
  color: var(--tp-text);
}

.all:disabled {
  opacity: 0.5;
}
</style>
