<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'

import { useLiveLists } from './liveLists'
import { navPages } from './navigation'
import PhoneShell from './phone/PhoneShell.vue'
import { usePhone } from './phone/platform'
import { shellBackground, shellBanners, shellFooter } from './shell'
import MySheet from './shell/MySheet.vue'
import NavRail from './shell/NavRail.vue'
import SearchSheet from './shell/SearchSheet.vue'
import TopBar from './shell/TopBar.vue'
import { useWorkspace } from './useWorkspace'

/**
 * The frame around every page: wallpaper and glass, the rail, the top bar, and the white panel the
 * page is written on. Phones get a frame of their own with the same parts (./phone/PhoneShell.vue).
 */
const route = useRoute()
const router = useRouter()
const phone = usePhone()
const { workspaceId, workspace, role, features } = useWorkspace()
useLiveLists(workspaceId)

const pages = computed(() => navPages(router.getRoutes(), role.value, features.value))
/** Settings pages and details belong to an entry of the rail that is not their own. */
const current = computed(() => String(route.meta.settings ? 'settings' : (route.meta.navParent ?? route.name)))

const searching = ref(false)
const accountOpen = ref(false)
const content = ref<HTMLElement | null>(null)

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
    <a href="#content" class="skip" @click.prevent="content?.focus()">{{ t('ui.toContent') }}</a>
    <TopBar :workspace-id="workspaceId" @search="searching = true" @account="accountOpen = true" />
    <div class="body">
      <NavRail :pages="pages" :workspace-id="workspaceId" :current="current" />
      <main id="content" ref="content" tabindex="-1" class="pane tp-pane">
        <template v-if="workspace">
          <component :is="part.component" v-for="part in shellBanners" :key="part.id" :workspace-id="workspaceId" />
          <div :key="current" class="view"><RouterView /></div>
        </template>
        <EmptyState v-else :title="t('shell.noWorkspace')" :description="t('shell.noWorkspaceHint')" />
      </main>
    </div>
    <template v-if="workspace">
      <component :is="part.component" v-for="part in shellFooter" :key="part.id" :workspace-id="workspaceId" class="footer" />
    </template>
  </div>

  <MySheet v-model:open="accountOpen" />
  <template v-if="workspace">
    <SearchSheet v-model:open="searching" :workspace-id="workspaceId" :pages="pages" :features="features" />
    <component :is="part.component" v-for="part in shellBackground" :key="part.id" :workspace-id="workspaceId" />
  </template>
</template>

<style scoped>
/* For the keyboard: past the bar and the rail, seen only while it has the focus. */
.skip {
  position: absolute;
  top: 8px;
  left: 50%;
  z-index: var(--tp-z-notice);
  padding: 8px 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  translate: -50% -200%;
}

/* Its shadow comes with it: from above the edge it would lie on the window like a stain. */
.skip:focus {
  box-shadow: var(--tp-pop-shadow);
  translate: -50% 0;
}

.pane:focus {
  outline: none;
}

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
  grid-template-columns: var(--tp-rail) minmax(0, 1fr);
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
  /* Tables and filters fit themselves to the panel, not to the window (`@container page`, in rem). */
  container: page / inline-size;
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

/* A strip takes the place of the margin below the panel. */
.footer {
  margin: 4px 0 -8px;
}

.view {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  animation: tp-view-in 0.32s var(--tp-spring);
}

@media (max-width: 860px) {
  .pane {
    padding: 16px;
  }
}
</style>
