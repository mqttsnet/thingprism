<script setup lang="ts">
import { computed, toRef } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { NavPage } from '../navigation'

/** One page of the rail: icon over its name, with the number of things waiting there. */
const props = defineProps<{ page: NavPage; workspaceId: string; current: boolean }>()

const badge = props.page.badge?.(toRef(props, 'workspaceId'))
const waiting = computed(() => badge?.value || 0)
</script>

<template>
  <RouterLink
    class="item"
    :to="{ name: page.key, params: { workspaceId } }"
    :aria-current="current ? 'page' : undefined"
    draggable="false"
  >
    <Icon :name="page.icon" :size="20" />
    <span>{{ t(page.label) }}</span>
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
  width: 68px;
  min-height: 50px;
  padding: 5px 0;
  border-radius: 13px;
  color: var(--tp-text-muted);
  font-size: 11.5px;
  line-height: 1.3;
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

em {
  position: absolute;
  top: 3px;
  right: 14px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 9px;
  background: var(--tp-warning-fill);
  color: var(--tp-on-primary);
  font-size: 10.5px;
  font-style: normal;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
}
</style>
