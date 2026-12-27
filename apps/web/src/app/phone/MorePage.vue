<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSession } from '../auth/session'
import { navPages, settingsGroups } from '../navigation'
import { useUpdateDialog, useUpdates } from '../updates/useUpdates'
import { useWorkspace } from '../useWorkspace'
import { IN_APP, switchServerUrl } from './platform'
import { morePages } from './tabs'

/** 更多: every page without a tab of its own, the settings page by page, and which workspace and server. */
const router = useRouter()
const session = useSession()
const { workspaceId, role, features } = useWorkspace()
const updates = useUpdates()
const updateDialog = useUpdateDialog()

const groups = computed(() => [
  { key: 'pages', label: '', pages: morePages(navPages(router.getRoutes(), role.value, features.value)) },
  ...settingsGroups(router.getRoutes(), role.value, session.user?.platform_role, features.value),
])
const workspaces = computed(() => session.workspaces.map((w) => ({ value: w.id, label: w.name })))
const chosenWorkspace = computed({
  get: () => workspaceId.value,
  set: (id) => void router.push({ name: 'home', params: { workspaceId: id } }),
})
const newVersion = computed(() => (updates.available.value ? updates.status.value?.latest?.version : undefined))

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}
</script>

<template>
  <PageHead :title="t('nav.more')" />
  <UiButton v-if="newVersion" icon="up2" wide data-testid="phone-update-entry" @click="updateDialog.show()">{{ t('shell.newVersion', { version: newVersion }) }}</UiButton>
  <SelectField v-if="workspaces.length > 1" v-model="chosenWorkspace" :label="t('shell.workspace')" :options="workspaces" />
  <section v-for="group in groups" :key="group.key">
    <h2 v-if="group.label" class="tp-heading">{{ t(group.label) }}</h2>
    <nav :aria-label="t(group.label || 'nav.pages')">
      <RouterLink v-for="page in group.pages" :key="page.key" :to="{ name: page.key, params: { workspaceId } }">
        <Icon :name="page.icon" />
        <span>{{ t(page.label) }}</span>
        <Icon name="next" :size="16" class="next" />
      </RouterLink>
    </nav>
  </section>
  <UiButton v-if="IN_APP" icon="server" wide class="server" @click="switchServer">{{ t('shell.switchServer') }}</UiButton>
</template>

<style scoped>
section {
  margin-top: 18px;
}

h2 {
  margin: 0 14px 6px;
}

nav {
  overflow: hidden;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

a {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 48px;
  padding: 0 14px;
  text-decoration: none;
}

a + a {
  border-top: 0.5px solid var(--tp-border);
}

a:active {
  background: var(--tp-soft-strong);
}

a span {
  flex: 1;
}

.next {
  color: var(--tp-text-faint);
}

.server {
  margin-top: 18px;
}
</style>
