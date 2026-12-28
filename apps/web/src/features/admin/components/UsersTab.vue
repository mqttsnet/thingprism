<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { PROVIDER_NAMES } from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { useEmailText } from '@/app/emailText'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import ActionMenu from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Icon from '@/shared/ui/Icon.vue'
import Pager from '@/shared/ui/Pager.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import StatusDot, { type Tone } from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { USERS_PER_PAGE, useUsers, type AdminUser, type UserStatus } from '../api'
import { useUserActions } from '../useUserActions'
import NewUserSheet from './NewUserSheet.vue'

/** 用户: everybody with an account on this installation, and those who wait for approval. */
type Filter = UserStatus | 'all'
const TONES: Record<UserStatus, Tone> = { active: 'ok', pending: 'warn', disabled: 'off' }

const session = useSession()
const emailText = useEmailText()
const router = useRouter()
const workspaceId = useWorkspaceId()
const actions = useUserActions()
const now = useNow()

const search = ref('')
const status = ref<Filter>('all')
const page = ref(0)
watch([search, status], () => (page.value = 0))
const users = useUsers(() => ({ q: search.value, status: status.value === 'all' ? undefined : status.value, page: page.value + 1 }))
const creating = ref(false)

const showWorkspaces = (user: AdminUser) =>
  router.push({ name: 'settings-admin', params: { workspaceId: workspaceId.value }, query: { tab: 'workspaces', user: user.id, name: user.display_name } })
</script>

<template>
  <div class="tools">
    <PillFilter
      v-model="status"
      :label="t('admin.user.filter')"
      :options="(['all', 'pending', 'active', 'disabled'] as const).map((value) => ({
        value,
        label: t(`admin.user.status.${value}`),
        count: value === 'pending' ? (users.data.value?.pending ?? 0) : undefined,
      }))"
    />
    <span class="tp-spacer" />
    <SearchField v-model="search" :label="t('admin.user.search')" :placeholder="t('admin.user.searchHint')" />
    <UiButton kind="primary" icon="plus" @click="creating = true">{{ t('admin.user.add') }}</UiButton>
  </div>
  <AsyncState :query="users" :what="t('admin.tab.users')">
    <EmptyState
      v-if="!users.data.value?.items.length"
      icon="users"
      :title="t(status === 'pending' ? 'admin.user.nobodyWaits' : 'admin.user.nobody')"
    />
    <table v-else class="tp-table">
      <thead>
        <tr>
          <th>{{ t('admin.user.column.user') }}</th>
          <th>{{ t('admin.user.column.status') }}</th>
          <th class="col-mid">{{ t('admin.user.column.workspaces') }}</th>
          <th class="col-low">{{ t('admin.user.column.seen') }}</th>
          <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="user in users.data.value.items" :key="user.id" data-testid="user-row" :data-email="user.email">
          <td>
            <b class="tp-strong">{{ user.display_name }}</b>
            <span v-if="user.id === session.user?.id" class="tp-sub"> · {{ t('team.you') }}</span>
            <span v-if="user.platform_role !== 'user'" class="tp-sub"> · {{ t(`platformRoles.${user.platform_role}`) }}</span>
            <div class="tp-sub signs">
              <!-- Who lets somebody in has to see whom. -->
              {{ user.status === 'pending' ? user.email : emailText(user.email) }}
              <span v-if="user.mfa_enabled" role="img" :aria-label="t('me.twoStep')" :title="t('me.twoStep')"><Icon name="lock" :size="13" /></span>
              <span v-for="p in user.providers" :key="p" role="img" :aria-label="PROVIDER_NAMES[p]" :title="PROVIDER_NAMES[p]"><Icon :name="p" :size="13" /></span>
            </div>
          </td>
          <td class="cell-nowrap"><StatusDot :tone="TONES[user.status]" /> {{ t(`admin.user.status.${user.status}`) }}<span v-if="!user.has_password && user.status !== 'pending'" class="tp-sub"> · {{ t('admin.user.noPassword') }}</span></td>
          <td class="col-mid">
            <button v-if="user.workspaces.length" type="button" class="spaces tp-sub" @click="showWorkspaces(user)">
              {{ user.workspaces.map((w) => w.name).join(' · ') }}
            </button>
          </td>
          <td class="col-low tp-sub cell-nowrap">{{ user.last_login_at ? sinceText(user.last_login_at, now) : t('admin.user.never') }}</td>
          <td class="cell-actions">
            <div v-if="actions.manageable(user)">
              <template v-if="user.status === 'pending'">
                <UiButton size="s" kind="primary" @click="actions.approve(user)">{{ t('admin.user.approve') }}</UiButton>
                <UiButton size="s" @click="actions.reject(user)">{{ t('admin.user.reject') }}</UiButton>
              </template>
              <ActionMenu v-else :actions="actions.menu(user)" :label="t('team.moreFor', { name: user.display_name })" />
            </div>
          </td>
        </tr>
      </tbody>
    </table>
    <Pager v-model="page" :total="users.data.value?.total ?? 0" :size="USERS_PER_PAGE" />
  </AsyncState>
  <NewUserSheet v-model:open="creating" />
</template>

<style scoped>
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.signs {
  display: flex;
  align-items: center;
  gap: 6px;
}

.spaces {
  text-align: left;
}

.spaces:hover {
  color: var(--tp-text);
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
