<script setup lang="ts">
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { Device } from '../api'
import { REMOTE_ROUTES, ROUTE_ICONS } from '../routesText'

/** 怎么连: every way to the computer, which one is taken, and why the others are not. */
const props = defineProps<{ device: Device }>()
const routeOf = (kind: (typeof REMOTE_ROUTES)[number]) => props.device.routes.find((r) => r.kind === kind)
</script>

<template>
  <ul>
    <li v-for="kind in REMOTE_ROUTES" :key="kind" :class="{ current: device.route === kind, missing: routeOf(kind)?.latency_ms == null }">
      <Icon :name="ROUTE_ICONS[kind]" :size="18" />
      <span class="words">
        <b>{{ t(`devices.route.${kind}`) }}</b>
        <span class="tp-sub">
          {{ routeOf(kind)?.latency_ms != null ? t('time.milliseconds', { value: routeOf(kind)!.latency_ms! }) : reasonText(routeOf(kind)?.reason) || t('devices.notThisWay') }}
        </span>
      </span>
      <span v-if="device.route === kind" class="tp-sub now">{{ t('devices.inUse') }}</span>
    </li>
  </ul>
</template>

<style scoped>
ul {
  display: grid;
  gap: 6px;
}

li {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 50px;
  padding: 6px 14px;
  border: 1px solid transparent;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.current {
  border-color: var(--tp-secondary);
  background: none;
}

.missing {
  opacity: 0.6;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 500;
}

.now {
  color: var(--tp-text);
  font-weight: 600;
}
</style>
