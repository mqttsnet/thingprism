<script setup lang="ts">
import {
  IconBuildingStore,
  IconChevronDown,
  IconDeviceDesktop,
  IconLogout,
  IconMenu2,
  IconMoon,
  IconSun,
  IconUserCircle,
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
import { computed, h, ref, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { APPEARANCE_LABELS, useAppearance } from './appearance'
import { useSession } from './auth/session'
import BrandLogo from './BrandLogo.vue'
import { navGroups, navItems } from './router'

const session = useSession()
const appearance = useAppearance()
const route = useRoute()
const router = useRouter()

const collapsed = ref(globalThis.innerWidth < 1100)

const workspaceId = computed(() => String(route.params.workspaceId))
const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))
const workspaceOptions = computed(() => session.workspaces.map((w) => ({ label: w.name, value: w.id })))

function icon(component: Component, size = 20) {
  return () => h(component, { size, stroke: '1.6' })
}

const isAdmin = computed(() => ['owner', 'admin'].includes(workspace.value?.role ?? ''))
const menuOptions = computed<MenuOption[]>(() =>
  navGroups(
    navItems(router.getRoutes()).filter(
      (item) => (!item.adminOnly || isAdmin.value) && (!item.superadminOnly || session.user?.is_superadmin),
    ),
  ).map(({ group, items }) => ({
    type: 'group',
    key: `group:${group}`,
    label: group,
    children: items.map((item) => ({ key: item.key, label: item.label, icon: item.icon && icon(item.icon) })),
  })),
)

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
      ]),
  },
  { key: 'divider', type: 'divider' },
  { key: 'account', label: '账号与登录', icon: icon(IconUserCircle, 18) },
  { key: 'logout', label: '退出登录', icon: icon(IconLogout, 18) },
])

function navigate(name: string) {
  router.push({ name, params: { workspaceId: workspaceId.value } })
}

function switchWorkspace(id: string) {
  router.push({ name: 'home', params: { workspaceId: id } })
}

async function onAccount(key: string) {
  if (key === 'account') {
    await router.push({ name: 'account', params: { workspaceId: workspaceId.value } })
  } else if (key === 'logout') {
    await session.logout()
    await router.replace({ name: 'login' })
  }
}
</script>

<template>
  <NLayout has-sider position="absolute">
    <NLayoutSider
      bordered
      collapse-mode="width"
      :collapsed="collapsed"
      :width="270"
      :collapsed-width="76"
      :native-scrollbar="false"
    >
      <div class="brand" :class="{ collapsed }">
        <BrandLogo :mark-only="collapsed" :height="collapsed ? 30 : 32" />
      </div>
      <NMenu
        class="nav"
        :class="{ collapsed }"
        :value="String(route.meta.navParent ?? route.name)"
        :options="menuOptions"
        :collapsed="collapsed"
        :collapsed-width="76"
        :collapsed-icon-size="22"
        :icon-size="20"
        :indent="16"
        @update:value="navigate"
      />
    </NLayoutSider>

    <!-- Header fixed, content scrolls in its own container (so pages can use position: sticky). -->
    <NLayout class="main">
      <NLayoutHeader bordered position="absolute" class="header">
        <div class="header-start">
          <NButton
            quaternary
            circle
            :aria-label="collapsed ? '展开侧边栏' : '收起侧边栏'"
            @click="collapsed = !collapsed"
          >
            <template #icon><IconMenu2 :size="22" stroke="1.6" /></template>
          </NButton>
          <NSelect
            v-if="workspaceOptions.length > 1"
            class="workspace-select"
            :value="workspaceId"
            :options="workspaceOptions"
            @update:value="switchWorkspace"
          />
          <span v-else-if="workspace" class="workspace-chip">
            <IconBuildingStore :size="18" stroke="1.6" />
            <span>{{ workspace.name }}</span>
          </span>
        </div>

        <div class="header-end">
          <NTooltip>
            <template #trigger>
              <NButton
                quaternary
                circle
                :aria-label="`外观：${APPEARANCE_LABELS[appearance.mode]}`"
                @click="appearance.cycle()"
              >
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

      <NLayoutContent position="absolute" class="content">
        <div class="page">
          <RouterView v-if="workspace" />
          <NResult v-else status="404" title="工作区不存在或无权访问" description="请从右上角切换到你所在的工作区。" />
        </div>
      </NLayoutContent>
    </NLayout>
  </NLayout>
</template>

<style scoped>
.brand {
  height: 64px;
  display: flex;
  align-items: center;
  padding: 0 24px;
}

.brand.collapsed {
  justify-content: center;
  padding: 0;
}

.nav {
  padding: 8px 12px 24px;
}

.nav.collapsed {
  padding: 8px 0 24px;
}

.nav.collapsed :deep(.n-menu-item-group-title) {
  display: none;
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
  justify-content: space-between;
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

.workspace-select {
  width: 240px;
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

.page {
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px;
}
</style>

<style>
.account-who {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 200px;
  padding: 10px 16px 8px;
}

.account-who span {
  font-size: 13px;
  color: var(--tp-text-muted);
}
</style>
