<script setup lang="ts">
import {
  IconBuildingStore,
  IconChevronDown,
  IconDeviceDesktop,
  IconInfoCircle,
  IconLogout,
  IconMenu2,
  IconMoon,
  IconPlus,
  IconSearch,
  IconSettings,
  IconSun,
  IconUser,
} from '@tabler/icons-vue'
import {
  NAvatar,
  NButton,
  NDropdown,
  NLayout,
  NLayoutContent,
  NLayoutHeader,
  NLayoutSider,
  NMenu,
  NResult,
  NSelect,
  NTooltip,
  type DropdownOption,
  type MenuOption,
} from 'naive-ui'
import { computed, h, onBeforeUnmount, onMounted, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { APPEARANCE_LABELS, useAppearance } from './appearance'
import { useSession } from './auth/session'
import BrandLogo from './BrandLogo.vue'
import CommandPalette from './CommandPalette.vue'
import { featureCommands, runCommand, type CommandContext } from './commands'
import { atLeast, navTree, ROLE_LABELS, type Role } from './navigation'
import { enabled } from './workspaceFeatures'
import { pickFiles } from './pickFiles'
import PhoneShell from './phone/PhoneShell.vue'
import { usePhone } from './phone/platform'
import { shellBackground, shellBanners, shellHeader } from './shell'
import UpdateDialog from './updates/UpdateDialog.vue'
import UpdateEntry from './updates/UpdateEntry.vue'

const session = useSession()
const appearance = useAppearance()
const route = useRoute()
const router = useRouter()
/** Phones get their own shell: a tab bar and an iOS-style navigation bar. */
const phone = usePhone()

const COLLAPSED_KEY = 'thingprism.nav.closed-sections'
const collapsed = ref(globalThis.innerWidth < 1100)
const isMac = /Mac|iPhone|iPad/.test(globalThis.navigator?.platform ?? '')
const shortcut = isMac ? '⌘K' : 'Ctrl K'

const workspaceId = computed(() => String(route.params.workspaceId))
const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))
const role = computed(() => workspace.value?.role)
const isSuperAdmin = computed(() => session.user?.platform_role === 'superadmin')
const workspaceOptions = computed(() => session.workspaces.map((w) => ({ label: w.name, value: w.id })))

function icon(component: Component, size = 20) {
  return () => h(component, { size, stroke: '1.6' })
}

// ---------------------------------------------------------------- navigation

const tree = computed(() => navTree(router.getRoutes(), role.value, workspace.value?.features))

const menuOptions = computed<MenuOption[]>(() =>
  tree.value.map((section) =>
    section.pages.length === 1
      ? { key: section.pages[0]!.key, label: section.pages[0]!.label, icon: icon(section.pages[0]!.icon ?? section.icon) }
      : {
          key: `section:${section.key}`,
          label: section.label,
          icon: icon(section.icon),
          children: section.pages.map((page) => ({ key: page.key, label: page.label })),
        },
  ),
)

const settingsOptions: MenuOption[] = [{ key: 'settings', label: '设置', icon: icon(IconSettings) }]

/** The highlighted entry: the page itself, or the list it belongs to on a detail page. */
const activeKey = computed(() => String(route.meta.navParent ?? route.name))
const inSettings = computed(() => route.matched.some((r) => r.path.endsWith('/settings')))

function readClosed(): string[] {
  try {
    return JSON.parse(globalThis.localStorage?.getItem(COLLAPSED_KEY) ?? '[]')
  } catch {
    return []
  }
}

const closedSections = ref<string[]>(readClosed())
const expandedKeys = computed(() =>
  tree.value
    .filter((s) => s.pages.length > 1)
    .map((s) => `section:${s.key}`)
    .filter((key) => !closedSections.value.includes(key) || sectionOf(activeKey.value) === key),
)

function sectionOf(pageKey: string): string | undefined {
  const section = tree.value.find((s) => s.pages.some((p) => p.key === pageKey))
  return section ? `section:${section.key}` : undefined
}

function onExpanded(keys: string[]) {
  closedSections.value = tree.value
    .filter((s) => s.pages.length > 1)
    .map((s) => `section:${s.key}`)
    .filter((key) => !keys.includes(key))
  globalThis.localStorage?.setItem(COLLAPSED_KEY, JSON.stringify(closedSections.value))
}

function navigate(name: string) {
  router.push({ name, params: { workspaceId: workspaceId.value } })
  if (globalThis.innerWidth < 760) collapsed.value = true
}

function switchWorkspace(id: string) {
  router.push({ name: 'home', params: { workspaceId: id } })
}

// ---------------------------------------------------------------- 新建 and the command palette

const context = computed<CommandContext>(() => ({ workspaceId: workspaceId.value, router, pickFiles }))
const createCommands = computed(() =>
  featureCommands.filter(
    (c) => c.group === 'create' && atLeast(role.value, c.minRole) && enabled(c.feature, workspace.value?.features),
  ),
)
const createOptions = computed<DropdownOption[]>(() =>
  createCommands.value.map((c) => ({
    key: c.id,
    label: c.label,
    icon: c.icon && icon(c.icon, 18),
  })),
)

function create(id: string) {
  const command = createCommands.value.find((c) => c.id === id)
  if (command) void runCommand(command, context.value)
}

const paletteOpen = ref(false)

function onKey(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    paletteOpen.value = !paletteOpen.value
  }
}

onMounted(() => globalThis.addEventListener('keydown', onKey))
onBeforeUnmount(() => globalThis.removeEventListener('keydown', onKey))
watch(() => route.fullPath, () => (paletteOpen.value = false))

// ---------------------------------------------------------------- header

const appearanceIcon = computed(() => ({ auto: IconDeviceDesktop, light: IconSun, dark: IconMoon })[appearance.mode])
const initial = computed(() => (session.user?.display_name.trim()[0] ?? '?').toUpperCase())

const accountOptions = computed<DropdownOption[]>(() => [
  {
    key: 'who',
    type: 'render',
    render: () =>
      h('div', { class: 'account-who' }, [
        h('strong', session.user?.display_name),
        h('span', session.user?.email),
        role.value ? h('span', `${workspace.value?.name} · ${ROLE_LABELS[role.value as Role] ?? role.value}`) : null,
      ]),
  },
  { key: 'divider', type: 'divider' },
  { key: 'settings-appearance', label: '个人设置', icon: icon(IconUser, 18) },
  { key: 'settings', label: '全部设置', icon: icon(IconSettings, 18) },
  { key: 'settings-about', label: '关于 ThingPrism', icon: icon(IconInfoCircle, 18) },
  { key: 'divider-2', type: 'divider' },
  { key: 'logout', label: '退出登录', icon: icon(IconLogout, 18) },
])

async function onAccount(key: string) {
  if (key === 'logout') {
    await session.logout()
    router.replace({ name: 'login' })
  } else navigate(key)
}
</script>

<template>
  <PhoneShell v-if="phone" />
  <NLayout v-else has-sider position="absolute">
    <NLayoutSider
      bordered
      collapse-mode="width"
      :collapsed="collapsed"
      :width="248"
      :collapsed-width="72"
      :native-scrollbar="false"
      content-class="sider"
    >
      <div class="brand" :class="{ collapsed }">
        <BrandLogo :mark-only="collapsed" :height="collapsed ? 30 : 32" />
      </div>

      <div v-if="createOptions.length" class="create" :class="{ collapsed }">
        <NDropdown trigger="click" :placement="collapsed ? 'right-start' : 'bottom-start'" :options="createOptions" @select="create">
          <NButton v-if="collapsed" type="primary" circle size="large" aria-label="新建">
            <template #icon><IconPlus :size="22" stroke="2" /></template>
          </NButton>
          <NButton v-else type="primary" block size="large" class="create-button">
            <template #icon><IconPlus :size="20" stroke="2" /></template>
            新建
            <IconChevronDown :size="16" stroke="2" class="create-chevron" />
          </NButton>
        </NDropdown>
      </div>

      <NMenu
        class="nav"
        :class="{ collapsed }"
        aria-label="主导航"
        :value="inSettings ? null : activeKey"
        :options="menuOptions"
        :expanded-keys="expandedKeys"
        :collapsed="collapsed"
        :collapsed-width="72"
        :collapsed-icon-size="22"
        :icon-size="20"
        :indent="18"
        :root-indent="16"
        @update:value="navigate"
        @update:expanded-keys="onExpanded"
      />

      <div class="nav-footer">
        <UpdateEntry v-if="isSuperAdmin" :collapsed="collapsed" />
        <NMenu
          :class="['nav', { collapsed }]"
          :value="inSettings ? 'settings' : null"
          :options="settingsOptions"
          :collapsed="collapsed"
          :collapsed-width="72"
          :collapsed-icon-size="22"
          :icon-size="20"
          :root-indent="16"
          @update:value="navigate"
        />
      </div>
    </NLayoutSider>

    <!-- Header fixed, content scrolls in its own container (so pages can use position: sticky). -->
    <NLayout class="main">
      <NLayoutHeader bordered position="absolute" class="header">
        <div class="header-start">
          <NButton quaternary circle :aria-label="collapsed ? '展开侧边栏' : '收起侧边栏'" @click="collapsed = !collapsed">
            <template #icon><IconMenu2 :size="22" stroke="1.6" /></template>
          </NButton>
          <NSelect
            v-if="workspaceOptions.length > 1"
            filterable
            class="workspace-select"
            :value="workspaceId"
            :options="workspaceOptions"
            aria-label="切换工作区"
            @update:value="switchWorkspace"
          />
          <span v-else-if="workspace" class="workspace-chip">
            <IconBuildingStore :size="18" stroke="1.6" />
            <span>{{ workspace.name }}</span>
          </span>
        </div>

        <button type="button" class="search-trigger" aria-label="搜索或执行命令" @click="paletteOpen = true">
          <IconSearch :size="18" stroke="1.7" />
          <span class="search-text">搜索作品、页面或操作</span>
          <kbd>{{ shortcut }}</kbd>
        </button>

        <div class="header-end">
          <template v-if="workspace">
            <component :is="part.component" v-for="part in shellHeader" :key="part.id" :workspace-id="workspaceId" />
          </template>
          <NTooltip>
            <template #trigger>
              <NButton quaternary circle :aria-label="`外观：${APPEARANCE_LABELS[appearance.mode]}`" @click="appearance.cycle()">
                <template #icon><component :is="appearanceIcon" :size="21" stroke="1.6" /></template>
              </NButton>
            </template>
            外观：{{ APPEARANCE_LABELS[appearance.mode] }}
          </NTooltip>

          <NDropdown trigger="click" placement="bottom-end" :options="accountOptions" @select="onAccount">
            <button type="button" class="account-trigger" aria-label="账户菜单">
              <NAvatar round :size="36" class="avatar">{{ initial }}</NAvatar>
              <IconChevronDown :size="16" stroke="1.8" class="tp-muted" />
            </button>
          </NDropdown>
        </div>
      </NLayoutHeader>

      <NLayoutContent position="absolute" class="content" :native-scrollbar="false">
        <div class="page">
          <div v-if="workspace && shellBanners.length" class="banners">
            <component :is="part.component" v-for="part in shellBanners" :key="part.id" :workspace-id="workspaceId" />
          </div>
          <RouterView v-if="workspace" />
          <NResult v-else status="404" title="工作区不存在或无权访问" description="请从右上角切换到你所在的工作区。" />
        </div>
      </NLayoutContent>
    </NLayout>

    <UpdateDialog v-if="isSuperAdmin" />
    <CommandPalette v-if="workspace" v-model:show="paletteOpen" :workspace-id="workspaceId" :role="role" :features="workspace.features" :context="context" />
    <template v-if="workspace">
      <component :is="part.component" v-for="part in shellBackground" :key="part.id" :workspace-id="workspaceId" />
    </template>
  </NLayout>
</template>

<style scoped>
:deep(.sider) {
  display: flex;
  flex-direction: column;
  min-height: 100%;
}

.brand {
  height: 64px;
  display: flex;
  align-items: center;
  padding: 0 24px;
  flex: none;
}

.brand.collapsed {
  justify-content: center;
  padding: 0;
}

.create {
  padding: 4px 16px 12px;
}

.create.collapsed {
  display: flex;
  justify-content: center;
  padding: 4px 0 12px;
}

.create-button {
  justify-content: flex-start;
}

.create-button :deep(.n-button__content) {
  flex: 1;
}

.create-chevron {
  margin-left: auto;
  opacity: 0.8;
}

.nav {
  padding: 4px 8px;
}

.nav.collapsed {
  padding: 4px 0;
}

.nav-footer {
  margin-top: auto;
  padding: 8px 0 16px;
  border-top: 1px solid var(--tp-border);
}

.main {
  position: relative;
}

.header {
  z-index: 10;
  height: 64px;
  padding: 0 24px 0 16px;
  display: flex;
  align-items: center;
  gap: 16px;
}

.content {
  top: 64px;
}

.header-start,
.header-end {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-end {
  margin-left: auto;
}

.workspace-select {
  width: 220px;
}

.workspace-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 36px;
  padding: 0 14px;
  border-radius: 18px;
  background: var(--tp-secondary-soft);
  color: var(--tp-secondary);
  font-weight: 600;
  white-space: nowrap;
}

.search-trigger {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  width: min(420px, 40vw);
  height: 38px;
  padding: 0 8px 0 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  color: var(--tp-text-muted);
  font: inherit;
  font-size: 14px;
  cursor: pointer;
  text-align: left;
}

.search-trigger:hover {
  border-color: var(--tp-secondary);
}

.search-trigger:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.search-text {
  flex: 1;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

kbd {
  padding: 2px 6px;
  border: 1px solid var(--tp-border);
  border-radius: 5px;
  background: var(--tp-surface);
  font-family: inherit;
  font-size: 12px;
}

.account-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 4px 2px 2px;
  border: 0;
  border-radius: 20px;
  background: transparent;
  cursor: pointer;
}

.account-trigger:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.avatar {
  background: var(--tp-primary);
  color: #fff;
  font-weight: 600;
}

/* Wide enough that a large monitor is not mostly empty margin; text-heavy pages (the editor, chats)
   keep their own narrower columns. */
.page {
  max-width: 1920px;
  margin: 0 auto;
  padding: 24px;
}

.banners:not(:empty) {
  display: grid;
  gap: 8px;
  margin-bottom: 16px;
}

@media (max-width: 760px) {
  .search-text,
  kbd,
  .workspace-chip span {
    display: none;
  }

  .search-trigger {
    width: 38px;
    padding: 0;
    justify-content: center;
  }

  .header {
    padding: 0 12px;
    gap: 8px;
  }

  .page {
    padding: 16px;
  }
}
</style>

<style>
.account-who {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 220px;
  padding: 10px 16px 8px;
}

.account-who span {
  font-size: 13px;
  color: var(--tp-text-muted);
}
</style>
