<script setup lang="ts">
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { labelText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { actionText, detailTexts } from '../labels'

/** Who did what, newest first, by area. */
type Group = Schemas['AuditGroup']
const GROUPS: readonly Group[] = ['member', 'account', 'pool', 'instance', 'device', 'proxy', 'toolkit', 'gateway', 'settings']
const PAGE = 50

const { workspaceId } = useWorkspace()
const now = useNow()
const group = ref<Group | ''>('')
const page = ref(0)
watch(group, () => (page.value = 0))

const events = useQuery({
  queryKey: ['audit', workspaceId, group, page],
  queryFn: () =>
    unwrap(
      api.GET('/api/workspaces/{workspace_id}/audit', {
        params: {
          path: { workspace_id: workspaceId.value },
          query: { group: group.value || undefined, limit: PAGE, offset: page.value * PAGE },
        },
      }),
    ),
  placeholderData: keepPreviousData,
})
const items = computed(() => events.data.value?.items ?? [])
const pages = computed(() => Math.max(1, Math.ceil((events.data.value?.total ?? 0) / PAGE)))
const options = computed(() => [
  { value: '' as Group | '', label: t('common.all') },
  ...GROUPS.map((key) => ({ value: key as Group | '', label: t(`audit.groups.${key}`) })),
])
</script>

<template>
  <PillFilter v-model="group" :options="options" :label="t('audit.filter')" class="filter" />
  <div class="tp-scroll tp-table-box">
    <AsyncState :query="events" :what="t('audit.title')">
      <EmptyState v-if="items.length === 0" :title="t('audit.empty')" />
      <table v-else class="tp-table">
        <tbody>
          <tr v-for="event in items" :key="event.id" data-testid="audit-row">
            <td class="tp-sub cell-nowrap when">{{ sinceText(event.created_at, now) }}</td>
            <td class="cell-nowrap"><b class="tp-strong">{{ event.actor_name }}</b></td>
            <td>
              {{ actionText(event) }}
              <span v-if="event.target_label"> · {{ labelText(event.target_label) }}</span>
              <span class="tp-sub">
                {{ [...detailTexts(event), ...(event.via_label ? [t('audit.via', { name: event.via_label })] : [])].join(' · ') }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="pages > 1" class="pager">
        <UiButton :disabled="page === 0" @click="page--">{{ t('audit.later') }}</UiButton>
        <span class="tp-sub">{{ t('audit.page', { page: page + 1, pages }) }}</span>
        <UiButton :disabled="page + 1 >= pages" @click="page++">{{ t('audit.earlier') }}</UiButton>
      </div>
    </AsyncState>
  </div>
</template>

<style scoped>
.filter {
  margin: 10px 0 6px;
}

.when {
  width: 110px;
}

.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 16px 0 4px;
}
</style>
