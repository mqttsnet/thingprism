<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'

import { useSession } from './auth/session'
import { navPages } from './navigation'
import PhoneShell from './phone/PhoneShell.vue'
import { usePhone } from './phone/platform'
import { shellBackground, shellBanners } from './shell'
import MySheet from './shell/MySheet.vue'
import NavRail from './shell/NavRail.vue'
import SearchSheet from './shell/SearchSheet.vue'
import TopBar from './shell/TopBar.vue'
import UpdateDialog from './updates/UpdateDialog.vue'
import { useWorkspace } from './useWorkspace'

/**
 * The frame around every page: wallpaper and glass, the rail, the top bar, and the white panel the
 * page is written on. Phones get a frame of their own with the same parts (./phone/PhoneShell.vue).
 */
const session = useSession()
const route = useRoute()
const router = useRouter()
const phone = usePhone()
const { workspaceId, workspace, role, features } = useWorkspace()

const pages = computed(() => navPages(router.getRoutes(), role.value, features.value))
/** Settings pages and details belong to an entry of the rail that is not their own. */
const current = computed(() => String(route.meta.settings ? 'settings' : (route.meta.navParent ?? route.name)))
const isSuperAdmin = computed(() => session.user?.platform_role === 'superadmin')

const searching = ref(false)
const accountOpen = ref(false)

function onKey(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    searching.value = !searching.value
  }
}
onMounted(() => globalThis.addEventListener('keydown', onKey))
onBeforeUnmount(() => globalThis.removeEventListener('keydown', onKey))
watch(() => route.fullPath, () => (searching.value = false))
</script>

<template>
  <PhoneShell v-if="phone" :pages="pages" :current="current" @search="searching = true" @account="accountOpen = true" />
  <div v-else class="window tp-glass">
    <TopBar :workspace-id="workspaceId" @search="searching = true" @account="accountOpen = true" />
    <div class="body">
      <NavRail :pages="pages" :workspace-id="workspaceId" :current="current" />
      <main class="pane tp-pane">
        <template v-if="workspace">
          <component :is="part.component" v-for="part in shellBanners" :key="part.id" :workspace-id="workspaceId" />
          <div :key="current" class="view"><RouterView /></div>
        </template>
        <EmptyState v-else :title="t('shell.noWorkspace')" :description="t('shell.noWorkspaceHint')" />
      </main>
    </div>
  </div>

  <UpdateDialog v-if="isSuperAdmin" />
  <MySheet v-model:open="accountOpen" />
  <template v-if="workspace">
    <SearchSheet v-model:open="searching" :workspace-id="workspaceId" :pages="pages" :features="features" />
    <component :is="part.component" v-for="part in shellBackground" :key="part.id" :workspace-id="workspaceId" />
  </template>
</template>

<style scoped>
.window {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  padding: 0 10px 10px;
  background: var(--tp-frame);
}

.body {
  display: grid;
  flex: 1;
  grid-template-columns: 76px minmax(0, 1fr);
  gap: 10px;
  min-height: 0;
}

.pane {
  position: relative;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-width: 0;
  padding: 22px 28px 20px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

.view {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  animation: tp-view-in 0.32s var(--tp-spring);
}

@media (max-width: 860px) {
  .body {
    grid-template-columns: 70px minmax(0, 1fr);
  }

  .pane {
    padding: 16px;
  }
}
</style>
