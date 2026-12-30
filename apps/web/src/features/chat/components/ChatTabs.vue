<script setup lang="ts">
import { computed, ref } from 'vue'

import { useAccountColors } from '@/features/accounts/colors'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { WebView } from '../api'
import { embedded } from '../embedded'
import type { ChatRow } from '../list'

export interface OpenChatTab {
  row: ChatRow
  view: WebView
  icon: string
  detached: boolean
}

/** Browser-style tab strip for every live chat session: account-colour accents, drag-to-reorder, zero state loss. */
const props = defineProps<{
  tabs: readonly OpenChatTab[]
  activeAccountId: string | undefined
  canAdd?: boolean
}>()
const emit = defineEmits<{
  select: [row: ChatRow]
  close: [view: WebView]
  closeOthers: [keepViewId: string]
  reorder: [fromViewId: string, toViewId: string]
  add: []
}>()
const colour = useAccountColors()

const activeTab = computed(() => props.tabs.find((tab) => tab.row.login.account_id === props.activeAccountId) ?? props.tabs[0])
const draggedId = ref<string | null>(null)
const dropOverId = ref<string | null>(null)

function onDragStart(event: DragEvent, viewId: string) {
  draggedId.value = viewId
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', viewId)
  }
}

function onDragOver(event: DragEvent, viewId: string) {
  if (!draggedId.value || draggedId.value === viewId) return
  event.preventDefault()
  dropOverId.value = viewId
}

function onDrop(viewId: string) {
  if (draggedId.value && draggedId.value !== viewId) {
    emit('reorder', draggedId.value, viewId)
  }
  draggedId.value = null
  dropOverId.value = null
}

function onDragEnd() {
  draggedId.value = null
  dropOverId.value = null
}

function tooltipOf(tab: OpenChatTab): string {
  const title = tab.view.engine === 'embedded' ? embedded.title(tab.view.id) : ''
  return [tab.row.account.name, tab.view.title, title].filter(Boolean).join(' · ')
}
</script>

<template>
  <div v-if="tabs.length" class="tabs" role="tablist" :aria-label="t('chat.tabs')">
    <div
      v-for="tab in tabs"
      :key="tab.view.id"
      role="tab"
      draggable="true"
      :aria-selected="tab.row.login.account_id === activeAccountId"
      :title="tooltipOf(tab)"
      :style="{ '--tab-accent': colour(tab.row.account.color) }"
      class="tab"
      :class="{
        active: tab.row.login.account_id === activeAccountId,
        cut: tab.view.state === 'cut',
        dragging: draggedId === tab.view.id,
        'drop-over': dropOverId === tab.view.id && draggedId !== tab.view.id,
      }"
      @click="emit('select', tab.row)"
      @auxclick.middle.prevent="emit('close', tab.view)"
      @dragstart="onDragStart($event, tab.view.id)"
      @dragover="onDragOver($event, tab.view.id)"
      @drop="onDrop(tab.view.id)"
      @dragend="onDragEnd"
    >
      <span class="badge">
        <Icon :name="tab.icon" :size="14" />
        <i
          class="dot"
          :class="{
            waiting: tab.view.state === 'opening' || (tab.view.engine === 'embedded' && embedded.arrival(tab.view.id) === 'waiting'),
            cut: tab.view.state === 'cut',
          }"
        />
      </span>
      <span class="label tp-ellipsis">{{ tab.row.account.name }}</span>
      <Icon v-if="tab.detached || tab.view.engine === 'browser'" name="open" :size="12" class="ext" />
      <button
        type="button"
        class="close"
        :aria-label="t('chat.closeTab', { name: tab.row.account.name })"
        @click.stop="emit('close', tab.view)"
      >
        <Icon name="x" :size="12" />
      </button>
    </div>
    <button
      v-if="canAdd"
      type="button"
      class="add-tab"
      :title="t('chat.addAccount')"
      :aria-label="t('chat.addAccount')"
      @click="emit('add')"
    >
      <Icon name="plus" :size="13" />
    </button>
    <span class="strip-spacer" />
    <button
      v-if="tabs.length > 1 && activeTab"
      type="button"
      class="close-others"
      :title="t('chat.closeOtherTabs')"
      @click="emit('closeOthers', activeTab.view.id)"
    >
      {{ t('chat.closeOtherTabs') }}
    </button>
  </div>
</template>

<style scoped>
.tabs {
  display: flex;
  flex: none;
  align-items: flex-end;
  gap: 4px;
  height: 38px;
  padding: 5px 10px 0;
  overflow-x: auto;
  scrollbar-width: none;
  border-bottom: 1px solid var(--tp-border);
  background: var(--tp-soft);
}

.tabs::-webkit-scrollbar {
  display: none;
}

.tab {
  display: flex;
  flex: 0 1 204px;
  min-width: 116px;
  align-items: center;
  gap: 7px;
  height: 32px;
  padding: 0 8px 0 10px;
  border: 1px solid transparent;
  border-bottom: none;
  border-radius: var(--tp-radius) var(--tp-radius) 0 0;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  cursor: pointer;
  user-select: none;
  transition:
    background 0.14s,
    color 0.14s,
    border-color 0.14s,
    opacity 0.14s;
}

.tab:hover {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}

.tab.dragging {
  opacity: 0.45;
}

.tab.drop-over {
  box-shadow: inset 2px 0 0 var(--tp-secondary);
}

.tab.active {
  position: relative;
  z-index: 1;
  border-color: var(--tp-border);
  border-top-color: var(--tab-accent, var(--tp-secondary));
  box-shadow: inset 0 2px 0 var(--tab-accent, var(--tp-secondary));
  background: var(--tp-surface);
  color: var(--tp-text);
  font-weight: 550;
}

.tab.active::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  background: var(--tp-surface);
}

.badge {
  position: relative;
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
}

.dot {
  position: absolute;
  right: -3px;
  bottom: -2px;
  width: 7px;
  height: 7px;
  border: 1.5px solid var(--tp-surface);
  border-radius: 50%;
  background: var(--tp-success);
}

.dot.waiting {
  background: var(--tp-secondary);
}

.dot.cut {
  background: var(--tp-warning);
}

.label {
  flex: 1;
  min-width: 0;
}

.ext {
  flex: none;
  opacity: 0.65;
}

.close {
  display: grid;
  flex: none;
  place-items: center;
  width: 18px;
  height: 18px;
  padding: 0;
  border-radius: 4px;
  color: inherit;
  opacity: 0.55;
  transition:
    background 0.12s,
    opacity 0.12s;
}

.close:hover {
  background: var(--tp-soft-strong);
  opacity: 1;
}

.add-tab {
  display: grid;
  flex: none;
  align-self: center;
  place-items: center;
  width: 24px;
  height: 24px;
  margin-bottom: 2px;
  border-radius: var(--tp-radius-s);
  color: var(--tp-text-muted);
  cursor: pointer;
  transition:
    background 0.12s,
    color 0.12s;
}

.add-tab:hover {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}

.strip-spacer {
  flex: 1;
  min-width: 8px;
}

.close-others {
  flex: none;
  align-self: center;
  margin-bottom: 2px;
  padding: 3px 8px;
  border-radius: var(--tp-radius-s);
  color: var(--tp-text-muted);
  font-size: 11.5px;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background 0.12s,
    color 0.12s;
}

.close-others:hover {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}
</style>
