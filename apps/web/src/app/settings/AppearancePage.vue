<script setup lang="ts">
import { IconDeviceDesktop, IconMoon, IconSun } from '@tabler/icons-vue'
import { NCard, NDescriptions, NDescriptionsItem, NTag } from 'naive-ui'

import { useSession } from '@/app/auth/session'

import { APPEARANCE_LABELS, useAppearance, type AppearanceMode } from '../appearance'
import { ROLE_LABELS, type Role } from '../navigation'

const appearance = useAppearance()
const session = useSession()

const modes: { mode: AppearanceMode; icon: typeof IconSun; hint: string }[] = [
  { mode: 'auto', icon: IconDeviceDesktop, hint: '随操作系统切换浅色和深色' },
  { mode: 'light', icon: IconSun, hint: '始终使用浅色' },
  { mode: 'dark', icon: IconMoon, hint: '始终使用深色' },
]
</script>

<template>
  <div class="stack">
    <NCard title="外观">
      <div class="modes" role="radiogroup" aria-label="外观">
        <button
          v-for="item in modes"
          :key="item.mode"
          type="button"
          role="radio"
          class="mode"
          :aria-checked="appearance.mode === item.mode"
          :class="{ active: appearance.mode === item.mode }"
          @click="appearance.set(item.mode)"
        >
          <component :is="item.icon" :size="26" stroke="1.5" />
          <strong>{{ APPEARANCE_LABELS[item.mode] }}</strong>
          <span class="tp-muted">{{ item.hint }}</span>
        </button>
      </div>
      <p class="tp-muted note">外观保存在当前浏览器里，换一台设备需要重新选择。</p>
    </NCard>

    <NCard title="账户">
      <NDescriptions :column="1" label-placement="left" bordered>
        <NDescriptionsItem label="名称">{{ session.user?.display_name }}</NDescriptionsItem>
        <NDescriptionsItem label="登录邮箱">{{ session.user?.email }}</NDescriptionsItem>
        <NDescriptionsItem label="所在工作区">
          <div class="workspaces">
            <span v-for="w in session.workspaces" :key="w.id">
              {{ w.name }}
              <NTag size="small" :bordered="false">{{ ROLE_LABELS[w.role as Role] ?? w.role }}</NTag>
            </span>
          </div>
        </NDescriptionsItem>
      </NDescriptions>
    </NCard>
  </div>
</template>

<style scoped>
.stack {
  display: grid;
  gap: 16px;
}

.modes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}

.mode {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.mode span {
  font-size: 13px;
}

.mode.active {
  border-color: var(--tp-primary);
  background: var(--tp-primary-soft);
}

.mode:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.note {
  margin: 12px 0 0;
  font-size: 13px;
}

.workspaces {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
}
</style>
