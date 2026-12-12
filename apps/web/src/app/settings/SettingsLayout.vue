<script setup lang="ts">
import { NMenu, NSelect, type MenuOption } from 'naive-ui'
import { computed, h } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { settingsTree } from '../navigation'

/**
 * Settings: a second-level navigation on the left (personal, workspace, system), the page on the
 * right. Features add pages with `meta.settings` in their routes; the member sees only those their
 * role allows.
 */
const route = useRoute()
const router = useRouter()
const { workspaceId, workspace, role } = useWorkspace()
const session = useSession()

const tree = computed(() =>
  settingsTree(router.getRoutes(), role.value, session.user?.platform_role, workspace.value?.features),
)
const current = computed(() => tree.value.flatMap((g) => g.pages).find((p) => p.key === route.name))
const currentGroup = computed(() => tree.value.find((g) => g.pages.some((p) => p.key === route.name)))

const options = computed<MenuOption[]>(() =>
  tree.value.map((group) => ({
    type: 'group',
    key: `group:${group.key}`,
    label: group.label,
    children: group.pages.map((page) => ({
      key: page.key,
      label: page.label,
      icon: page.icon && (() => h(page.icon!, { size: 18, stroke: '1.6' })),
    })),
  })),
)

const selectOptions = computed(() =>
  tree.value.map((group) => ({
    type: 'group' as const,
    key: group.key,
    label: group.label,
    children: group.pages.map((page) => ({ label: page.label, value: page.key })),
  })),
)

function open(name: string) {
  router.push({ name, params: { workspaceId: workspaceId.value } })
}
</script>

<template>
  <PageHeader
    :title="current?.label ?? '设置'"
    :trail="[workspace?.name ?? '', '设置', ...(currentGroup ? [currentGroup.label] : [])]"
  />
  <div class="settings">
    <nav class="side" aria-label="设置导航">
      <NMenu :value="String(route.name)" :options="options" :indent="12" @update:value="open" />
    </nav>
    <NSelect
      class="mobile-nav"
      :value="String(route.name)"
      :options="selectOptions"
      aria-label="设置页面"
      @update:value="open"
    />
    <section class="body">
      <p v-if="current?.description" class="description tp-muted">{{ current.description }}</p>
      <RouterView />
    </section>
  </div>
</template>

<style scoped>
.settings {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

.side {
  position: sticky;
  top: 0;
  padding: 8px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
}

.mobile-nav {
  display: none;
}

.body {
  min-width: 0;
  max-width: 920px;
}

.description {
  margin: -8px 0 16px;
  font-size: 14px;
}

@media (max-width: 860px) {
  .settings {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }

  .side {
    display: none;
  }

  .mobile-nav {
    display: block;
  }
}

/* Phones list the settings pages on 我的 and come back there with 返回. */
@media (max-width: 760px) {
  .mobile-nav {
    display: none;
  }
}
</style>
