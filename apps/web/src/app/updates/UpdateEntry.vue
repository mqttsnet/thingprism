<script setup lang="ts">
import { IconArrowBigUpLines } from '@tabler/icons-vue'
import { NTooltip } from 'naive-ui'
import { watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { promptOnce, useUpdateDialog, useUpdates } from './useUpdates'

/**
 * The side navigation's 有新版本 entry, for super admins while a newer release is available (and
 * not skipped). The first time a browser sees a version, the 发现新版本 dialog opens by itself.
 */
defineProps<{ collapsed: boolean }>()

const { status, available } = useUpdates()
const { t } = useI18n()
const dialog = useUpdateDialog()

watch(
  () => (available.value ? status.value?.latest?.version : undefined),
  (version) => {
    if (version && promptOnce(version)) dialog.show()
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="available && status?.latest" class="entry-wrap" :class="{ collapsed }">
    <NTooltip :disabled="!collapsed" placement="right">
      <template #trigger>
        <button type="button" class="entry" data-testid="update-entry" @click="dialog.show()">
          <IconArrowBigUpLines :size="20" stroke="1.7" />
          <span v-if="!collapsed" class="label">{{ t('updates.entry.label') }}</span>
          <span v-if="!collapsed" class="version">v{{ status.latest.version }}</span>
          <span class="dot" aria-hidden="true" />
        </button>
      </template>
      {{ t('updates.entry.tooltip', { version: status.latest.version }) }}
    </NTooltip>
  </div>
</template>

<style scoped>
.entry-wrap {
  padding: 0 16px 8px;
}

.entry-wrap.collapsed {
  display: flex;
  justify-content: center;
  padding: 0 0 8px;
}

.entry {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border: 0;
  border-radius: var(--tp-radius);
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.collapsed .entry {
  width: 44px;
  justify-content: center;
  padding: 0;
}

.entry:hover {
  filter: brightness(0.97);
}

.entry:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.label {
  flex: 1;
  text-align: left;
}

.version {
  font-size: 13px;
  font-weight: 500;
}

.dot {
  position: absolute;
  top: 7px;
  right: 7px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--tp-primary);
}

.entry-wrap:not(.collapsed) .dot {
  display: none;
}
</style>
