<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { listText, t } from '@/shared/i18n/text'
import { dayText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Pager from '@/shared/ui/Pager.vue'
import { RowOf } from '@/shared/ui/row'
import SearchField from '@/shared/ui/SearchField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAdminWorkspaces, useWorkspaceDefaults, WORKSPACES_PER_PAGE, type AdminWorkspace, type WorkspacePlan } from '../api'
import PlanSheet from './PlanSheet.vue'

/** 工作区: what each workspace may use and how large it may grow. Never what is in it. */
const session = useSession()
const route = useRoute()
const router = useRouter()
const isSuperadmin = computed(() => session.user?.platform_role === 'superadmin')

const search = ref('')
const page = ref(0)
/** Only the workspaces of one user, coming from the list of users. */
const userId = computed(() => (typeof route.query.user === 'string' ? route.query.user : undefined))
const userName = computed(() => (typeof route.query.name === 'string' ? route.query.name : ''))
watch([search, userId], () => (page.value = 0))
const workspaces = useAdminWorkspaces(() => ({ q: search.value, user: userId.value, page: page.value + 1 }))
const defaults = useWorkspaceDefaults()
const editing = ref<AdminWorkspace | 'defaults' | null>(null)

const count = (used: number, most: number | null | undefined) => (most ? `${used} / ${most}` : String(used))
const featuresOf = (plan: WorkspacePlan) => listText(plan.features.map((f) => t(`features.${f}`))) || t('securityEvent.noFeatures')
const planText = (plan: WorkspacePlan) =>
  [
    featuresOf(plan),
    plan.max_members ? t('securityEvent.members', { count: plan.max_members }) : t('securityEvent.membersFree'),
    plan.max_accounts ? t('securityEvent.accounts', { count: plan.max_accounts }) : t('securityEvent.accountsFree'),
  ].join(' · ')
const everybody = () => router.replace({ query: { tab: 'workspaces' } })
</script>

<template>
  <SettingRow
    v-if="defaults.data.value"
    icon="box"
    :title="t('admin.workspace.defaults')"
    :description="planText(defaults.data.value)"
    data-testid="workspace-defaults"
  >
    <UiButton v-if="isSuperadmin" @click="editing = 'defaults'">{{ t('common.change') }}</UiButton>
  </SettingRow>
  <div class="tools">
    <UiButton v-if="userId" icon="x" @click="everybody">{{ t('admin.workspace.onlyOf', { name: userName }) }}</UiButton>
    <p v-else class="tp-sub">{{ t('admin.workspace.hint') }}</p>
    <span class="tp-spacer" />
    <SearchField v-model="search" :label="t('admin.workspace.search')" :placeholder="t('admin.workspace.searchHint')" />
  </div>
  <AsyncState :query="workspaces" :what="t('admin.tab.workspaces')">
    <EmptyState v-if="!workspaces.data.value?.items.length" icon="box" :title="t('admin.workspace.none')" />
    <table v-else class="tp-table">
      <thead>
        <tr>
          <th>{{ t('admin.workspace.column.name') }}</th>
          <th>{{ t('admin.workspace.column.features') }}</th>
          <th class="col-mid">{{ t('admin.workspace.column.members') }}</th>
          <th class="col-mid">{{ t('admin.workspace.column.accounts') }}</th>
          <th class="col-low">{{ t('admin.workspace.column.since') }}</th>
          <th><span class="tp-visually-hidden">{{ t('common.change') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="space in workspaces.data.value.items" :key="space.id" data-testid="workspace-row">
          <td>
            <b class="tp-strong">{{ space.name }}</b>
            <div class="tp-sub">{{ listText(space.owners.map((o) => o.display_name)) || t('admin.workspace.noOwner') }}</div>
          </td>
          <td>{{ featuresOf(space) }}</td>
          <td class="col-mid tp-number">{{ count(space.member_count, space.max_members) }}</td>
          <td class="col-mid tp-number">{{ count(space.account_count, space.max_accounts) }}</td>
          <td class="col-low tp-sub cell-nowrap">{{ dayText(space.created_at) }}</td>
          <td class="cell-actions"><div><RowOf :name="space.name"><UiButton size="s" @click="editing = space">{{ t('common.change') }}</UiButton></RowOf></div></td>
        </tr>
      </tbody>
    </table>
    <Pager v-model="page" :total="workspaces.data.value?.total ?? 0" :size="WORKSPACES_PER_PAGE" />
  </AsyncState>
  <PlanSheet v-model:target="editing" :defaults="defaults.data.value" />
</template>

<style scoped>
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 14px 0 8px;
}

.tools p {
  max-width: 460px;
}
</style>
