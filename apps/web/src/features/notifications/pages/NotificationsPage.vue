<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NCard, NSwitch, useMessage } from 'naive-ui'
import { ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'

import { savePreferences, usePreferences, type Category } from '../api'

/** What this member hears about by mail, in this workspace. Everything is on until they turn it off. */
const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const queryClient = useQueryClient()
const prefs = usePreferences(workspaceId)
const saving = ref<Category | null>(null)

async function toggle(key: Category, enabled: boolean) {
  const current = prefs.data.value
  if (!current) return
  const muted = current.categories.filter((c) => (c.key === key ? !enabled : !c.enabled)).map((c) => c.key)
  saving.value = key
  try {
    const saved = await savePreferences(workspaceId.value, muted)
    queryClient.setQueryData(['notification-preferences', workspaceId.value], saved)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    saving.value = null
  }
}
</script>

<template>
  <NCard data-testid="notification-preferences">
    <template v-if="prefs.data.value">
      <NAlert v-if="!prefs.data.value.mail_enabled" type="info" :bordered="false" class="alert">
        这个工作区还没有启用邮件服务，下面的设置会在启用后生效。
        <RouterLink v-if="isAdmin" :to="{ name: 'settings-mail', params: { workspaceId } }">去设置邮件服务</RouterLink>
        <template v-else>请管理员在「设置 → 邮件服务」里配置。</template>
      </NAlert>
      <p class="tp-muted intro">
        提醒发到 <strong>{{ prefs.data.value.email }}</strong>。几分钟内的提醒合成一封，不会一件事一封。
      </p>
      <ul class="list">
        <li v-for="c in prefs.data.value.categories" :key="c.key" data-testid="notification-category" :data-key="c.key">
          <div>
            <strong>{{ c.label }}</strong>
            <span class="tp-muted small">{{ c.description }}</span>
          </div>
          <NSwitch
            :value="c.enabled"
            :loading="saving === c.key"
            :aria-label="c.label"
            @update:value="(v: boolean) => toggle(c.key, v)"
          />
        </li>
      </ul>
    </template>
  </NCard>
</template>

<style scoped>
.alert {
  margin-bottom: 16px;
}

.intro {
  margin: 0 0 16px;
  font-size: 13px;
}

.list {
  display: grid;
  gap: 4px;
  max-width: 640px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 0;
  border-bottom: 1px solid var(--tp-border);
}

.list li:last-child {
  border-bottom: 0;
}

.list li div {
  display: grid;
  gap: 2px;
}

.small {
  font-size: 12px;
}
</style>
