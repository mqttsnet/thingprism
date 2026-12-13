<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NButton, NCard, NForm, NFormItem, NInput, NRadioButton, NRadioGroup, useMessage } from 'naive-ui'
import { reactive, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'

import { putSearchSettings, searchWeb, useSearchSettings, type SearchSettingsIn } from '../api'

const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const queryClient = useQueryClient()
const settings = useSearchSettings(workspaceId, isAdmin)

const form = reactive<{ provider: SearchSettingsIn['provider']; base_url: string; api_key: string }>({
  provider: 'none',
  base_url: '',
  api_key: '',
})
const saving = ref(false)

watch(
  () => settings.data.value,
  (value) => {
    if (!value) return
    form.provider = value.provider
    form.base_url = value.base_url ?? ''
    form.api_key = ''
  },
  { immediate: true },
)

async function save() {
  saving.value = true
  try {
    const saved = await putSearchSettings(workspaceId.value, {
      provider: form.provider,
      base_url: form.provider === 'searxng' ? form.base_url : null,
      api_key: form.api_key || null,
    })
    queryClient.setQueryData(['search-settings', workspaceId.value], saved)
    form.api_key = ''
    if (saved.provider === 'none') message.success('已保存联网搜索设置')
    else await trySearch()
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    saving.value = false
  }
}

/** A wrong address or key would otherwise only show up later, in 资料, as a failed search. */
async function trySearch() {
  try {
    const { results } = await searchWeb(workspaceId.value, 'ThingPrism')
    message.success(`已保存。试搜了一次，搜索服务返回 ${results.length} 条结果`)
  } catch (error) {
    message.warning(`已保存，但试搜失败：${error instanceof ApiError ? error.message : '连不上搜索服务'}`, { duration: 8000 })
  }
}
</script>

<template>
  <NCard data-testid="search-settings">
    <p class="tp-muted intro">没有配置时，仍可以直接粘贴网页链接保存为资料。</p>
    <NForm label-placement="top" class="form">
      <NFormItem label="搜索服务">
        <NRadioGroup v-model:value="form.provider">
          <NRadioButton value="none">不使用</NRadioButton>
          <NRadioButton value="searxng">SearXNG</NRadioButton>
          <NRadioButton value="brave">Brave Search</NRadioButton>
        </NRadioGroup>
      </NFormItem>
      <NFormItem v-if="form.provider === 'searxng'" label="SearXNG 地址">
        <NInput v-model:value="form.base_url" :input-props="{ 'aria-label': 'SearXNG 地址' }" placeholder="https://searx.example.com" />
      </NFormItem>
      <NFormItem v-if="form.provider === 'brave'" label="API Key">
        <NInput
          v-model:value="form.api_key"
          :input-props="{ 'aria-label': 'API Key' }"
          type="password"
          show-password-on="click"
          :placeholder="settings.data.value?.key_hint ? `已保存 ${settings.data.value.key_hint}，留空保持不变` : '填写 Brave Search 的 API Key'"
        />
      </NFormItem>
      <NAlert v-if="settings.data.value?.key_status === 'unreadable'" type="error" :bordered="false" class="alert">
        保存的密钥无法解密（服务密钥可能已更换），请重新填写。
      </NAlert>
      <NButton type="primary" :loading="saving" @click="save">{{ form.provider === 'none' ? '保存' : '保存并试搜' }}</NButton>
    </NForm>
  </NCard>
</template>

<style scoped>
.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.form {
  max-width: 520px;
}

.alert {
  margin-bottom: 12px;
}
</style>
