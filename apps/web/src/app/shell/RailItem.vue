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
const badge = props.page.badge?.(toRef(props, 'workspaceId'))
const waiting = computed(() => badge?.value || 0)
/** Only icons: the name is a tooltip then, and stays there for screen readers. */
const slim = computed(() => look.look.rail === 'slim')
</script>

<template>
  <RouterLink
    class="item"
    :class="look.look.rail"
    :to="{ name: page.key, params: { workspaceId } }"
    :aria-current="current ? 'page' : undefined"
    :title="slim ? t(page.label) : undefined"
    draggable="false"
  >
    <Icon :name="page.icon" :size="20" />
    <span :class="{ 'tp-visually-hidden': slim }">{{ t(page.label) }}</span>
    <NoticeDot :page="page" class="notice" />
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

.notice {
  position: absolute;
  top: 7px;
  right: calc(50% - 16px);
}

.wide .notice {
  top: calc(50% - 3px);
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
