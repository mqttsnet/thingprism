<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'

import type { Proxy } from '../api'
import { useProxyActions } from '../useProxyActions'

/** What to do with selected proxies; stands at the foot of the list while any are ticked. */
const props = defineProps<{ proxies: readonly Proxy[] }>()
const emit = defineEmits<{ clear: [] }>()
const actions = useProxyActions()
const busy = ref(false)
const changedCount = computed(() => props.proxies.filter((p) => p.state === 'changed').length)

async function checkSelected() {
  busy.value = true
  const ok = await actions.checkMany(props.proxies.map((p) => p.id))
  busy.value = false
  if (ok) emit('clear')
}

async function acceptSelected() {
  busy.value = true
  const ok = await actions.acceptExitMany(props.proxies)
  busy.value = false
  if (ok) emit('clear')
}

async function removeIdle() {
  busy.value = true
  const ok = await actions.removeUnusedMany(props.proxies)
  busy.value = false
  if (ok) emit('clear')
}
</script>

<template>
  <div class="batch tp-selection-toolbar" role="toolbar" :aria-label="t('proxies.selected', { count: proxies.length })">
    <b>{{ t('proxies.selected', { count: proxies.length }) }}</b>
    <button type="button" :disabled="busy" :title="t('proxies.checkSelected')" @click="checkSelected">
      <Icon name="radar" :size="16" /><span>{{ t('proxies.checkSelected') }}</span>
    </button>
    <button v-if="changedCount" type="button" :disabled="busy" :title="t('proxies.acceptSelected')" @click="acceptSelected">
      <Icon name="check" :size="16" /><span>{{ t('proxies.acceptSelected') }}</span>
    </button>
    <button type="button" :disabled="busy" :title="t('proxies.removeIdle')" @click="removeIdle">
      <Icon name="trash" :size="16" /><span>{{ t('proxies.removeIdle') }}</span>
    </button>
    <IconButton icon="x" :label="t('proxies.clearSelection')" @click="emit('clear')" />
  </div>
</template>

<style scoped>
.batch {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
  margin-top: 10px;
  padding: 7px 8px 7px 16px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-text);
  color: var(--tp-surface);
  animation: tp-view-in 0.32s var(--tp-spring);
}

b {
  flex: 1;
  font-weight: 600;
  white-space: nowrap;
}

button {
  color: inherit;
}

.batch > button:not(.icon-button) {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 11px;
  border-radius: var(--tp-radius-m);
  font-size: 13px;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

.batch > button:hover:not(:disabled) {
  background: color-mix(in srgb, var(--tp-surface) 18%, transparent);
  color: inherit;
}

.batch > button:disabled {
  opacity: 0.55;
  cursor: default;
}

@media (max-width: 1000px) {
  button span {
    display: none;
  }
}

@media (max-width: 760px) {
  .batch {
    position: sticky;
    bottom: calc(env(safe-area-inset-bottom) + 58px);
    z-index: 5;
  }
}
</style>
