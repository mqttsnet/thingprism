<script setup lang="ts">
import { ref, watch } from 'vue'

import SecurityEventList from '@/app/auth/SecurityEventList.vue'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Pager from '@/shared/ui/Pager.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'

import { SECURITY_PER_PAGE, useSecurityLog, type SecurityGroup } from '../api'

/** 安全日志 of the whole installation: sign-ins, failures, and what administrators did. */
type Filter = SecurityGroup | 'all' | 'failures'
const FILTERS: readonly Filter[] = ['all', 'failures', 'auth', 'admin', 'system']
const filter = ref<Filter>('all')
const ip = ref('')
const page = ref(0)
watch([filter, ip], () => (page.value = 0))

const events = useSecurityLog(() => ({
  group: filter.value === 'all' || filter.value === 'failures' ? undefined : filter.value,
  failures: filter.value === 'failures',
  ip: ip.value.trim(),
  page: page.value,
}))
</script>

<template>
  <div class="tools">
    <PillFilter v-model="filter" :label="t('admin.security.filter')" :options="FILTERS.map((value) => ({ value, label: t(`admin.security.group.${value}`) }))" />
    <span class="tp-spacer" />
    <SearchField v-model="ip" :label="t('admin.security.address')" :placeholder="t('admin.security.address')" />
  </div>
  <p class="tp-sub">{{ t('admin.security.hint') }}</p>
  <AsyncState :query="events" :what="t('admin.tab.security')">
    <EmptyState v-if="!events.data.value?.items.length" icon="lock" :title="t('admin.security.none')" />
    <SecurityEventList v-else :events="events.data.value.items" named @address="ip = $event" />
    <Pager v-model="page" :total="events.data.value?.total ?? 0" :size="SECURITY_PER_PAGE" />
  </AsyncState>
</template>

<style scoped>
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
</style>
