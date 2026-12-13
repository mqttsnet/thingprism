<script setup lang="ts">
import { IconSearch } from '@tabler/icons-vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { NButton, NCard, NCheckbox, NEmpty, NInput, NRadioButton, NRadioGroup, NResult, NSpin, NTag } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { securityDetails, securitySource } from '@/app/auth/securityEvents'
import { useSession } from '@/app/auth/session'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

/** The installation's security log for super admins: sign-ins, failures and user administration. */
type Group = Schemas['SecurityGroup']
const GROUPS: { key: Group | ''; label: string }[] = [
  { key: '', label: '全部' },
  { key: 'auth', label: '登录与账号' },
  { key: 'admin', label: '平台管理' },
  { key: 'system', label: '系统' },
]
const PAGE = 50

const session = useSession()
const isSuperadmin = computed(() => session.user?.platform_role === 'superadmin')
const group = ref<Group | ''>('')
const failures = ref(false)
const ip = ref('')
const page = ref(0)
watch([group, failures, ip], () => (page.value = 0))

const events = useQuery({
  queryKey: computed(() => ['security-events', group.value, failures.value, ip.value.trim(), page.value]),
  queryFn: () =>
    unwrap(
      api.GET('/api/admin/security-events', {
        params: {
          query: {
            group: group.value || undefined,
            failures: failures.value || undefined,
            ip: ip.value.trim() || undefined,
            limit: PAGE,
            offset: page.value * PAGE,
          },
        },
      }),
    ),
  enabled: isSuperadmin,
  placeholderData: keepPreviousData,
})
const items = computed(() => events.data.value?.items ?? [])
const pages = computed(() => Math.ceil((events.data.value?.total ?? 0) / PAGE))

/** Click an address to see everything from it. */
function byIp(value: string | null) {
  if (value) ip.value = value
}
</script>

<template>
  <NResult v-if="!isSuperadmin" status="403" title="需要超级管理员权限" description="只有超级管理员可以查看安全日志。" />
  <NCard v-else size="small">
    <p class="tp-muted intro">
      记录整个 ThingPrism 的登录、失败的尝试、两步验证、设备下线，以及用户、注册和工作区功能的管理操作。工作区里对账号、发布和成员的操作在各工作区的「操作记录」里。
    </p>
    <div class="filters">
      <NRadioGroup v-model:value="group" size="small">
        <NRadioButton v-for="g in GROUPS" :key="g.key" :value="g.key">{{ g.label }}</NRadioButton>
      </NRadioGroup>
      <NCheckbox v-model:checked="failures">只看失败</NCheckbox>
      <NInput v-model:value="ip" size="small" clearable placeholder="按 IP 筛选" class="ip" :input-props="{ 'aria-label': '按 IP 筛选' }">
        <template #prefix><IconSearch :size="14" /></template>
      </NInput>
    </div>
    <NSpin :show="events.isFetching.value && !events.data.value">
      <NEmpty v-if="events.isSuccess.value && !items.length" description="没有符合条件的记录" />
      <ol v-else class="events">
        <li v-for="e in items" :key="e.id" data-testid="security-row">
          <time class="tp-muted">{{ formatDateTime(e.created_at) }}</time>
          <div class="body">
            <div class="line">
              <NTag v-if="e.failed" size="small" type="error" :bordered="false">{{ e.action_label }}</NTag>
              <strong v-else>{{ e.action_label }}</strong>
              <span v-if="e.email" class="who">{{ e.email }}</span>
              <span v-if="e.actor_name && e.actor_id !== e.user_id" class="tp-muted">由 {{ e.actor_name }} 操作</span>
              <span v-if="securityDetails(e)">{{ securityDetails(e) }}</span>
            </div>
            <div v-if="securitySource(e)" class="source tp-muted">
              <a v-if="e.ip" href="#" @click.prevent="byIp(e.ip)">{{ securitySource(e) }}</a>
              <template v-else>{{ securitySource(e) }}</template>
            </div>
          </div>
        </li>
      </ol>
    </NSpin>
    <div v-if="pages > 1" class="pager">
      <NButton size="small" :disabled="page === 0" @click="page--">上一页</NButton>
      <span class="tp-muted">{{ page + 1 }} / {{ pages }}</span>
      <NButton size="small" :disabled="page + 1 >= pages" @click="page++">下一页</NButton>
    </div>
  </NCard>
</template>

<style scoped>
.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}

.ip {
  width: 200px;
}

.events {
  margin: 0;
  padding: 0;
  list-style: none;
}

.events li {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr);
  align-items: baseline;
  gap: 2px 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--tp-border);
  font-size: 13px;
}

time {
  font-size: 12px;
}

.body {
  display: grid;
  gap: 2px;
}

.line {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
}

.who {
  font-weight: 600;
  overflow-wrap: anywhere;
}

.source {
  font-size: 12px;
}

.source a {
  color: inherit;
}

.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin-top: 12px;
}

@media (max-width: 640px) {
  .events li {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
