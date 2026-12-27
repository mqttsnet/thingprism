<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import HistoryBars from '@/shared/ui/HistoryBars.vue'
import Icon from '@/shared/ui/Icon.vue'

import type { Proxy } from '../../api'
import { historyStats } from '../../state'

/** How it did lately, and how quickly each vendor answers through it. */
const props = defineProps<{ proxy: Proxy; now: Date }>()
const { vendorIcon, vendorLabel } = useVendors()

const CHECKS = 24
const stats = computed(() => historyStats(props.proxy.history))
</script>

<template>
  <DrawerSection :title="t('proxies.recent')">
    <HistoryBars :values="proxy.history" :count="CHECKS" large />
    <p class="tp-sub stats">
      <span v-if="stats?.average">{{ t('proxies.average', { ms: stats.average }) }}</span>
      <span v-if="stats">{{ t('proxies.success', { percent: stats.success }) }}</span>
      <span class="when">{{ proxy.checked_at ? t('proxies.checkedAt', { when: sinceText(proxy.checked_at, now) }) : t('proxies.neverChecked') }}</span>
    </p>
    <p v-if="proxy.error" class="tp-sub tp-warn">{{ reasonText(proxy.error) }}</p>
  </DrawerSection>
  <DrawerSection v-if="proxy.reach.length" :title="t('proxies.reach')">
    <div class="reach">
      <div v-for="r in proxy.reach" :key="r.vendor_id">
        <Icon :name="vendorIcon(r.vendor_id) ?? 'globe'" :size="18" />
        <span class="tp-ellipsis">{{ vendorLabel(r.vendor_id) }}</span>
        <b :class="{ 'tp-warn': r.latency_ms === null }">
          {{ r.latency_ms === null ? t('proxies.state.down') : t('time.milliseconds', { value: r.latency_ms }) }}
        </b>
      </div>
    </div>
  </DrawerSection>
</template>

<style scoped>
.stats {
  display: flex;
  gap: 16px;
  margin-top: 6px;
}

.when {
  margin-left: auto;
}

.reach {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.reach div {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  padding: 9px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font-size: 13px;
}

.reach span {
  flex: 1;
}

b {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
</style>
