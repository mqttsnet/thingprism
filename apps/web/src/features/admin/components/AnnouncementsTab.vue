<script setup lang="ts">
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import AnnouncementManager from '@/features/notifications/components/AnnouncementManager.vue'
import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'

/** 公告: for this workspace, or for everybody on the installation. Each to those who may write them. */
type Scope = 'workspace' | 'system'
const session = useSession()
const { isAdmin, workspaceId } = useWorkspace()
const scopes = computed<Scope[]>(() => [
  ...(isAdmin.value ? (['workspace'] as const) : []),
  ...(session.user?.platform_role === 'superadmin' ? (['system'] as const) : []),
])
const chosen = ref<Scope | null>(null)
const scope = computed({ get: () => chosen.value ?? scopes.value[0] ?? 'workspace', set: (next) => (chosen.value = next) })
</script>

<template>
  <Segmented
    v-if="scopes.length > 1"
    v-model="scope"
    :label="t('admin.announcement.scope')"
    :options="scopes.map((value) => ({ value, label: t(`admin.announcement.${value}`) }))"
    class="scope"
  />
  <AnnouncementManager :key="scope" :scope="scope" :workspace-id="workspaceId" />
</template>

<style scoped>
.scope {
  margin-bottom: 14px;
}
</style>
