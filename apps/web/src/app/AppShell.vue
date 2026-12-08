<script setup lang="ts">
import { NButton, NLayout, NLayoutContent, NLayoutHeader, NLayoutSider, NMenu, NSelect, NSpace, NText } from 'naive-ui'
import type { MenuOption } from 'naive-ui'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useSession } from './auth/session'
import { navItems } from './router'

const session = useSession()
const route = useRoute()
const router = useRouter()

const workspaceId = computed(() => String(route.params.workspaceId))
const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))

const workspaceOptions = computed(() => session.workspaces.map((w) => ({ label: w.name, value: w.id })))

const menuOptions = computed<MenuOption[]>(() => navItems(router.getRoutes()))

function navigate(name: string) {
  router.push({ name, params: { workspaceId: workspaceId.value } })
}

function switchWorkspace(id: string) {
  router.push({ name: 'home', params: { workspaceId: id } })
}

async function logout() {
  await session.logout()
  router.replace({ name: 'login' })
}
</script>

<template>
  <NLayout has-sider position="absolute">
    <NLayoutSider bordered :width="208" content-style="padding: 16px 8px">
      <div class="brand">ThingPrism</div>
      <NMenu :value="String(route.name)" :options="menuOptions" @update:value="navigate" />
    </NLayoutSider>
    <NLayout>
      <NLayoutHeader bordered class="header">
        <NSelect
          v-if="workspaceOptions.length > 1"
          class="workspace-select"
          size="small"
          :value="workspaceId"
          :options="workspaceOptions"
          @update:value="switchWorkspace"
        />
        <NText v-else strong>{{ workspace?.name }}</NText>
        <NSpace align="center">
          <NText depth="3">{{ session.user?.display_name }}</NText>
          <NButton size="small" quaternary @click="logout">退出登录</NButton>
        </NSpace>
      </NLayoutHeader>
      <NLayoutContent content-style="padding: 24px">
        <RouterView v-if="workspace" />
        <NText v-else type="error">工作区不存在或无权访问。</NText>
      </NLayoutContent>
    </NLayout>
  </NLayout>
</template>

<style scoped>
.brand {
  font-weight: 700;
  font-size: 18px;
  padding: 4px 12px 16px;
}
.header {
  height: 56px;
  padding: 0 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.workspace-select {
  width: 220px;
}
</style>
