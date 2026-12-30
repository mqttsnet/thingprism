<script setup lang="ts">
import { computed, toRef } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import { useLook } from '../look'
import type { NavPage } from '../navigation'
import NoticeDot from './NoticeDot.vue'

/** One page of the rail: icon and name, with the number of things waiting there. */
const props = defineProps<{ page: NavPage; workspaceId: string; current: boolean }>()

const look = useLook()
const workspace = toRef(props, 'workspaceId')
const badge = props.page.badge?.(workspace)
const status = props.page.status?.(workspace)
const waiting = computed(() => badge?.value || 0)
const health = computed(() => (waiting.value ? null : (status?.value ?? null)))
/** Only icons: the name is a tooltip then, and stays there for screen readers. */
const slim = computed(() => look.look.rail === 'slim')
const tip = computed(() => {
  const parts = [slim.value ? t(props.page.label) : '', health.value?.label ?? ''].filter(Boolean)
  return parts.length ? parts.join(' · ') : undefined
})
</script>

<template>
  <RouterLink
    class="item"
    :class="look.look.rail"
    :to="{ name: page.key, params: { workspaceId } }"
    :aria-current="current ? 'page' : undefined"
    :title="tip"
    draggable="false"
  >
    <Icon :name="page.icon" :size="20" />
    <span :class="{ 'tp-visually-hidden': slim }">{{ t(page.label) }}</span>
    <NoticeDot v-if="!health" :page="page" class="notice" />
    <i
      v-if="health"
      class="health"
      :class="health.tone"
      role="img"
      :aria-label="health.label ?? t(page.label)"
    />
    <em v-if="waiting" :aria-label="t('nav.waiting', { count: waiting })">{{ waiting > 99 ? '99+' : waiting }}</em>
  </RouterLink>
</template>

<style scoped>
.item {
  position: relative;
  z-index: 1;
  display: grid;
  flex: none;
  gap: 3px;
  justify-items: center;
  align-content: center;
  width: 100%;
  min-height: var(--tp-rail-item);
  padding: 5px 2px;
  border-radius: var(--tp-radius-card);
  color: var(--tp-text-muted);
  font-size: 11.5px;
  line-height: 1.25;
  text-align: center;
  text-decoration: none;
  transition: color 0.16s;
  user-select: none;
}

.item svg {
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.item:hover,
.item[aria-current] {
  color: var(--tp-text);
}

.item[aria-current] {
  font-weight: 600;
}

.item:active svg {
  transform: scale(0.92);
  transition-duration: 0.06s;
}

.wide {
  grid-template-columns: auto 1fr;
  justify-items: start;
  align-items: center;
  gap: 11px;
  padding: 8px 12px;
  font-size: 13.5px;
  text-align: left;
}

em {
  position: absolute;
  top: 3px;
  right: calc(50% - 24px);
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--tp-warning-fill);
  color: var(--tp-badge-text);
  font-size: 10.5px;
  font-style: normal;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
}

.notice,
.health {
  position: absolute;
  top: 7px;
  right: calc(50% - 16px);
}

.health {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  box-shadow: 0 0 0 2px var(--tp-surface);
}

.health.error {
  background: var(--tp-error);
}

.health.warn {
  background: var(--tp-warning-fill);
}

.wide .notice,
.wide .health {
  top: calc(50% - 4px);
  right: 14px;
}

.wide em {
  top: calc(50% - 8px);
  right: 10px;
}

.slim em {
  right: 0;
}
</style>
