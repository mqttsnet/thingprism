<script setup lang="ts">
import { IconDeviceDesktop, IconMoon, IconSun } from '@tabler/icons-vue'
import { NButton, NCard, NDescriptions, NDescriptionsItem, NInput, NTag, useMessage } from 'naive-ui'
import { ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { errorText } from '@/shared/api/client'

import { APPEARANCE_LABELS, useAppearance, type AppearanceMode } from '../appearance'
import { ROLE_LABELS, type Role } from '../navigation'

const appearance = useAppearance()
const session = useSession()
const message = useMessage()

/** The display name, edited in place: shown to the members of every workspace. */
const editingName = ref(false)
const name = ref('')
const savingName = ref(false)

function editName() {
  name.value = session.user?.display_name ?? ''
  editingName.value = true
}

async function saveName() {
  const value = name.value.trim()
  if (!value || value === session.user?.display_name) {
    editingName.value = false
    return
  }
  savingName.value = true
  try {
    await session.rename(value)
    editingName.value = false
    message.success('名称已修改')
  } catch (error) {
    message.error(errorText(error, '修改失败，请稍后重试'))
  } finally {
    savingName.value = false
  }
}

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
        <NDescriptionsItem label="名称">
          <form v-if="editingName" class="name-form" @submit.prevent="saveName">
            <NInput
              v-model:value="name"
              size="small"
              maxlength="80"
              autofocus
              :input-props="{ 'aria-label': '名称' }"
              @keydown.esc="editingName = false"
            />
            <NButton size="small" type="primary" attr-type="submit" :loading="savingName" :disabled="!name.trim()">保存</NButton>
            <NButton size="small" quaternary @click="editingName = false">取消</NButton>
          </form>
          <span v-else class="name">
            {{ session.user?.display_name }}
            <NButton size="small" quaternary type="primary" data-testid="rename" @click="editName">修改</NButton>
          </span>
        </NDescriptionsItem>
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

.name,
.name-form {
  display: flex;
  align-items: center;
  gap: 8px;
}

.name-form .n-input {
  max-width: 260px;
}

.workspaces {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
}
</style>
