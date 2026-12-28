<script setup lang="ts">
import { computed, type Component } from 'vue'

import { useSession } from '@/app/auth/session'
import { platformAtLeast, type PlatformRole } from '@/app/navigation'
import { useWorkspace } from '@/app/useWorkspace'
import MailSettingsPage from '@/features/notifications/pages/MailSettingsPage.vue'
import { t } from '@/shared/i18n/text'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'

import AnnouncementsTab from '../components/AnnouncementsTab.vue'
import RegistrationTab from '../components/RegistrationTab.vue'
import SecurityLogTab from '../components/SecurityLogTab.vue'
import UsersTab from '../components/UsersTab.vue'
import WorkspacesTab from '../components/WorkspacesTab.vue'

/**
 * 管理, in one place: the installation's users, workspaces and sign-up for its administrators, mail and
 * announcements for those of a workspace too. It never shows what is in a workspace.
 */
interface Tab {
  key: string
  component: Component
  role: PlatformRole
  /** Administrators of the workspace see it as well. */
  workspace?: boolean
}
const TABS: readonly Tab[] = [
  { key: 'users', component: UsersTab, role: 'admin' },
  { key: 'workspaces', component: WorkspacesTab, role: 'admin' },
  { key: 'registration', component: RegistrationTab, role: 'admin' },
  { key: 'mail', component: MailSettingsPage, role: 'superadmin', workspace: true },
  { key: 'announcements', component: AnnouncementsTab, role: 'superadmin', workspace: true },
  { key: 'security', component: SecurityLogTab, role: 'superadmin' },
]

const session = useSession()
const { isAdmin } = useWorkspace()
const tabs = computed(() => TABS.filter((tab) => (tab.workspace && isAdmin.value) || platformAtLeast(session.user?.platform_role, tab.role)))
const query = useQueryParam('tab')
const current = computed(() => tabs.value.find((tab) => tab.key === query.value) ?? tabs.value[0])
const key = computed<string | null>({ get: () => current.value?.key ?? null, set: (next) => (query.value = next === tabs.value[0]?.key ? null : next) })
</script>

<template>
  <PageHead :title="t('nav.administration')" />
  <div class="tabs">
    <Segmented v-model="key" :label="t('admin.tabs')" :options="tabs.map((tab) => ({ value: tab.key, label: t(`admin.tab.${tab.key}`) }))" />
  </div>
  <div :key="key ?? ''" class="tp-scroll tp-table-box">
    <component :is="current.component" v-if="current" />
  </div>
</template>

<style scoped>
.tabs {
  flex: none;
  overflow-x: auto;
  margin: 4px 0 16px;
}

.tabs > * {
  width: max-content;
}
</style>
