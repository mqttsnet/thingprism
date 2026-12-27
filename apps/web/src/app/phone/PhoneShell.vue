<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'

import { pageLabel, type NavPage } from '../navigation'
import { shellBanners, shellHeader } from '../shell'
import LiveSign from '../shell/LiveSign.vue'
import { useWorkspace } from '../useWorkspace'
import { isTabRoot, MORE_ROUTE, phoneTabs, tabOf } from './tabs'

/**
 * The frame on a phone: a bar on top (back, the page's name once its own large title has scrolled
 * away, search) and tabs at the bottom. The page scrolls the document itself, so tapping the status
 * bar and rubber-band scrolling work as everywhere else.
 */
const props = defineProps<{ pages: readonly NavPage[]; current: string }>()
const emit = defineEmits<{ search: []; account: [] }>()

const route = useRoute()
const router = useRouter()
const { workspaceId, workspace } = useWorkspace()

const tabs = computed(() => phoneTabs(props.pages))
const activeTab = computed(() => tabOf(props.current))
const title = computed(() => t(pageLabel(route) ?? 'nav.pages'))
const root = computed(() => isTabRoot(String(route.name)))

function goBack() {
  // Through history when the page was opened from inside the app, else up to the list it belongs to.
  if (window.history.state?.back) router.back()
  else void router.push({ name: route.meta.navParent ?? MORE_ROUTE, params: { workspaceId: workspaceId.value } })
}

function onTab(key: string) {
  if (key === route.name) window.scrollTo({ top: 0, behavior: 'smooth' })
}

const scrolled = ref(false)
/** Height at which the page's large title has gone behind the bar. */
const TITLE_GONE = 44

function onScroll() {
  scrolled.value = window.scrollY > TITLE_GONE
}
onMounted(() => window.addEventListener('scroll', onScroll, { passive: true }))
onBeforeUnmount(() => window.removeEventListener('scroll', onScroll))
watch(() => route.fullPath, () => requestAnimationFrame(onScroll))
</script>

<template>
  <div class="phone">
    <header class="bar tp-glass" :class="{ scrolled }">
      <div class="side">
        <button v-if="!root" type="button" class="back" @click="goBack"><Icon name="back" :size="24" />{{ t('nav.back') }}</button>
        <template v-else-if="workspace">
          <component :is="part.component" v-for="part in shellHeader" :key="part.id" :workspace-id="workspaceId" />
        </template>
      </div>
      <span class="title tp-ellipsis" :class="{ shown: scrolled || !root }">{{ title }}</span>
      <div class="side end">
        <IconButton icon="search" :label="t('common.search')" :size="22" @click="emit('search')" />
        <IconButton icon="users" :label="t('me.title')" :size="22" @click="emit('account')" />
      </div>
    </header>

    <main class="page">
      <LiveSign />
      <template v-if="workspace">
        <component :is="part.component" v-for="part in shellBanners" :key="part.id" :workspace-id="workspaceId" />
        <div :key="current" class="view"><RouterView /></div>
      </template>
      <EmptyState v-else :title="t('shell.noWorkspace')" />
    </main>

    <nav class="tabs tp-glass" :aria-label="t('nav.main')">
      <RouterLink
        v-for="tab in tabs"
        :key="tab.key"
        :to="{ name: tab.key, params: { workspaceId } }"
        :aria-current="tab.key === activeTab ? 'page' : undefined"
        @click="onTab(tab.key)"
      >
        <Icon :name="tab.icon" :size="24" />
        <span>{{ t(tab.label) }}</span>
      </RouterLink>
    </nav>
  </div>
</template>

<style scoped>
.phone {
  --bar: 44px;
  --tabs: 50px;

  min-height: 100dvh;
}

.bar,
.tabs {
  position: fixed;
  right: 0;
  left: 0;
  z-index: 20;
  background: color-mix(in srgb, var(--tp-surface) 80%, transparent);
  backdrop-filter: saturate(180%) blur(20px);
}

.bar {
  top: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  height: calc(var(--bar) + env(safe-area-inset-top));
  padding: env(safe-area-inset-top) max(10px, env(safe-area-inset-right)) 0 max(8px, env(safe-area-inset-left));
}

.scrolled {
  border-bottom: 0.5px solid var(--tp-border);
}

.side {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.end {
  justify-content: flex-end;
}

.back {
  display: flex;
  align-items: center;
  height: 44px;
  font-size: 16px;
}

.title {
  max-width: 52vw;
  font-size: 16px;
  font-weight: 600;
  opacity: 0;
  transition: opacity 0.2s ease;
}

.title.shown {
  opacity: 1;
}

.page {
  padding: calc(var(--bar) + env(safe-area-inset-top) + 8px) max(16px, env(safe-area-inset-right))
    calc(var(--tabs) + env(safe-area-inset-bottom) + 24px) max(16px, env(safe-area-inset-left));
}

.view {
  display: flex;
  flex-direction: column;
  animation: tp-view-in 0.32s var(--tp-spring);
}

.tabs {
  bottom: 0;
  display: grid;
  grid-auto-columns: 1fr;
  grid-auto-flow: column;
  padding-bottom: env(safe-area-inset-bottom);
  border-top: 0.5px solid var(--tp-border);
}

.tabs a {
  display: grid;
  gap: 1px;
  place-content: center;
  justify-items: center;
  height: var(--tabs);
  color: var(--tp-text-muted);
  font-size: 10.5px;
  text-decoration: none;
}

.tabs a[aria-current] {
  color: var(--tp-text);
  font-weight: 600;
}

.tabs svg {
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.tabs a:active svg {
  transform: scale(0.9);
  transition-duration: 0.06s;
}
</style>
