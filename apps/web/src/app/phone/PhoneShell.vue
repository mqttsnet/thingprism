<script setup lang="ts">
import { IconChevronLeft, IconPlus, IconSearch } from '@tabler/icons-vue'
import { NResult } from 'naive-ui'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useSession } from '../auth/session'
import CommandPalette from '../CommandPalette.vue'
import { featureCommands, runCommand, type CommandContext } from '../commands'
import { atLeast, navTree, pageLabel } from '../navigation'
import { pickFiles } from '../pickFiles'
import ActionSheet from './ActionSheet.vue'
import { isTabRoot, ME_ROUTE, phoneTabs, tabOf, type PhoneTab } from './tabs'

/**
 * The shell on a phone, laid out like an iOS app: a navigation bar on top (back, the page title once
 * the page's own large title has scrolled away, search and 新建) and a tab bar at the bottom. The
 * page scrolls the document itself, so the status bar tap and rubber-band scrolling work as usual.
 */
const session = useSession()
const route = useRoute()
const router = useRouter()

const workspaceId = computed(() => String(route.params.workspaceId))
const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))
const role = computed(() => workspace.value?.role)

const tree = computed(() => navTree(router.getRoutes(), role.value))
const tabs = computed(() => phoneTabs(tree.value))

/** The page that stands for this one in the navigation: itself, or the list a detail page belongs to. */
const pageKey = computed(() => String(route.meta.navParent ?? route.name))
const activeTab = computed(() => tabOf(tabs.value, pageKey.value))
const currentTab = computed(() => tabs.value.find((tab) => tab.key === activeTab.value))

/** Pages of one tab are switched with a segmented control in the navigation bar. */
const segments = computed(() =>
  isTabRoot(tabs.value, String(route.name)) && (currentTab.value?.pages.length ?? 0) > 1 ? currentTab.value!.pages : null,
)

const title = computed(() => pageLabel(route) ?? '')

/** Where 返回 goes: the list of a detail page, or 我的 for pages reached from there. */
const back = computed(() => {
  if (route.meta.navParent) {
    const parent = tree.value.flatMap((s) => s.pages).find((p) => p.key === route.meta.navParent)
    return { label: parent?.label ?? '返回', name: route.meta.navParent }
  }
  if (isTabRoot(tabs.value, String(route.name))) return null
  return { label: '我的', name: ME_ROUTE }
})

const immersive = computed(() => route.matched.some((r) => r.meta.immersive))

function go(name: string) {
  return router.push({ name, params: { workspaceId: workspaceId.value } })
}

function goBack() {
  // Back through history when the page was opened from inside the app, else up to its list.
  if (window.history.state?.back) router.back()
  else if (back.value) void go(back.value.name)
}

/** The last page seen in each tab, so switching tabs comes back to it, as iOS does. */
const lastPage = reactive<Record<string, string>>({})
watch(
  () => route.name,
  (name) => {
    if (name && isTabRoot(tabs.value, String(name))) lastPage[activeTab.value] = String(name)
  },
  { immediate: true },
)

function tabTarget(tab: PhoneTab): string {
  return lastPage[tab.key] ?? tab.pages[0]?.key ?? ME_ROUTE
}

function openTab(tab: PhoneTab) {
  if (tab.key === activeTab.value && route.name === tabTarget(tab)) {
    window.scrollTo({ top: 0, behavior: 'smooth' })
    return
  }
  // A second tap on the current tab goes back to its first page.
  const target = tab.key === activeTab.value ? (tab.pages[0]?.key ?? ME_ROUTE) : tabTarget(tab)
  void go(target)
}

// ---------------------------------------------------------------- scrolling

const scrolled = ref(false)
const titleShown = ref(false)

function onScroll() {
  scrolled.value = window.scrollY > 4
  // The page's large title (PageHeader) is about 40px tall: show the small one once it is gone.
  titleShown.value = window.scrollY > 44
}

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  onScroll()
})
onBeforeUnmount(() => window.removeEventListener('scroll', onScroll))
watch(() => route.fullPath, () => requestAnimationFrame(onScroll))

// ---------------------------------------------------------------- 新建 and search

const context = computed<CommandContext>(() => ({ workspaceId: workspaceId.value, router, pickFiles }))
const createCommands = computed(() => featureCommands.filter((c) => c.group === 'create' && atLeast(role.value, c.minRole)))
const createOptions = computed(() => createCommands.value.map((c) => ({ key: c.id, label: c.label, icon: c.icon })))
const createOpen = ref(false)
const paletteOpen = ref(false)

function create(id: string) {
  const command = createCommands.value.find((c) => c.id === id)
  if (command) void runCommand(command, context.value)
}

watch(() => route.fullPath, () => (paletteOpen.value = false))
</script>

<template>
  <div class="phone" :class="{ immersive }">
    <header class="navbar" :class="{ scrolled }">
      <div class="nav-start">
        <button v-if="back" type="button" class="back" :aria-label="`返回${back.label}`" @click="goBack">
          <IconChevronLeft :size="30" stroke="2" />
          <span>{{ back.label }}</span>
        </button>
      </div>
      <div class="nav-center">
        <div v-if="segments" class="segmented" role="tablist" aria-label="切换页面">
          <button
            v-for="page in segments"
            :key="page.key"
            type="button"
            role="tab"
            :aria-selected="page.key === route.name"
            :class="{ active: page.key === route.name }"
            @click="go(page.key)"
          >
            {{ page.label }}
          </button>
        </div>
        <span v-else class="nav-title" :class="{ shown: titleShown || !!back }">{{ title }}</span>
      </div>
      <div class="nav-end">
        <button type="button" class="nav-icon" aria-label="搜索或执行命令" @click="paletteOpen = true">
          <IconSearch :size="23" stroke="1.8" />
        </button>
        <button v-if="createOptions.length" type="button" class="nav-icon" aria-label="新建" @click="createOpen = true">
          <IconPlus :size="26" stroke="1.8" />
        </button>
      </div>
    </header>

    <main class="phone-page">
      <RouterView v-if="workspace" />
      <NResult v-else status="404" title="工作区不存在或无权访问" description="请在「我的」里切换到你所在的工作区。" />
    </main>

    <nav v-if="!immersive" class="tabbar" aria-label="主导航">
      <a
        v-for="tab in tabs"
        :key="tab.key"
        :href="router.resolve({ name: tabTarget(tab), params: { workspaceId } }).href"
        class="tab"
        :class="{ active: tab.key === activeTab }"
        :aria-current="tab.key === activeTab ? 'page' : undefined"
        @click.prevent="openTab(tab)"
      >
        <component :is="tab.icon" :size="26" :stroke="tab.key === activeTab ? 2 : 1.6" />
        <span>{{ tab.label }}</span>
      </a>
    </nav>

    <ActionSheet v-model:show="createOpen" title="新建" :options="createOptions" @select="create" />
    <CommandPalette v-if="workspace" v-model:show="paletteOpen" :workspace-id="workspaceId" :role="role" :context="context" />
  </div>
</template>

<style scoped>
.phone {
  --nav-height: 44px;
  --tab-height: 50px;
  /* Sticky parts of a page (an editor toolbar, a batch bar) stop at the bars, not under them. */
  --tp-sticky-top: calc(var(--nav-height) + env(safe-area-inset-top));
  --tp-sticky-bottom: calc(var(--tab-height) + env(safe-area-inset-bottom));
  min-height: 100dvh;
  background: var(--tp-page);
}

.navbar,
.tabbar,
.phone-page {
  box-sizing: border-box;
}

.navbar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 100;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  height: calc(var(--nav-height) + env(safe-area-inset-top));
  padding: env(safe-area-inset-top) max(8px, env(safe-area-inset-right)) 0 max(4px, env(safe-area-inset-left));
  background: color-mix(in srgb, var(--tp-page) 80%, transparent);
  -webkit-backdrop-filter: saturate(180%) blur(20px);
  backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 0.5px solid transparent;
  transition: border-color 0.2s ease;
}

.navbar.scrolled {
  border-bottom-color: var(--tp-border);
}

.nav-start,
.nav-end {
  display: flex;
  align-items: center;
  min-width: 0;
}

.nav-end {
  justify-content: flex-end;
  gap: 2px;
}

.back {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  height: 44px;
  padding: 0 8px 0 0;
  border: 0;
  background: transparent;
  color: var(--tp-primary);
  font: inherit;
  font-size: 17px;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}

.back span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  margin-left: -4px;
}

.nav-title {
  display: block;
  max-width: 52vw;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: 17px;
  font-weight: 600;
  color: var(--tp-text);
  opacity: 0;
  transition: opacity 0.2s ease;
}

.nav-title.shown {
  opacity: 1;
}

.nav-icon {
  display: inline-grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border: 0;
  background: transparent;
  color: var(--tp-primary);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}

.segmented {
  display: flex;
  padding: 2px;
  border-radius: 9px;
  background: color-mix(in srgb, var(--tp-text) 8%, transparent);
}

.segmented button {
  min-width: 56px;
  height: 30px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}

.segmented button.active {
  background: var(--tp-surface);
  font-weight: 600;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.12);
}

.phone-page {
  padding: calc(var(--nav-height) + env(safe-area-inset-top) + 8px) max(16px, env(safe-area-inset-right))
    calc(var(--tab-height) + env(safe-area-inset-bottom) + 24px) max(16px, env(safe-area-inset-left));
}

.phone.immersive {
  --tp-sticky-bottom: env(safe-area-inset-bottom);
}

.immersive .phone-page {
  padding-bottom: calc(env(safe-area-inset-bottom) + 16px);
}

.tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 100;
  display: flex;
  height: calc(var(--tab-height) + env(safe-area-inset-bottom));
  padding: 0 env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);
  background: color-mix(in srgb, var(--tp-surface) 82%, transparent);
  -webkit-backdrop-filter: saturate(180%) blur(20px);
  backdrop-filter: saturate(180%) blur(20px);
  border-top: 0.5px solid var(--tp-border);
}

.tab {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  padding-top: 2px;
  color: var(--tp-text-muted);
  font-size: 10px;
  font-weight: 500;
  text-decoration: none;
  -webkit-tap-highlight-color: transparent;
}

.tab.active {
  color: var(--tp-primary);
}
</style>
