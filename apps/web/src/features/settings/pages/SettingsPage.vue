<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconPlus } from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NCard,
  NCheckbox,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NRadioButton,
  NRadioGroup,
  NResult,
  NSwitch,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import {
  checkProvider,
  createProvider,
  deleteProvider,
  updateProvider,
  useProviders,
  type Provider,
} from '@/features/ai/api'
import { putSearchSettings, useSearchSettings, type SearchSettingsIn } from '@/features/research/api'
import { ApiError } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

const { workspaceId, workspace } = useWorkspace()
const isAdmin = computed(() => ['owner', 'admin'].includes(workspace.value?.role ?? ''))
const message = useMessage()
const queryClient = useQueryClient()

const providers = useProviders(workspaceId, isAdmin)
const searchSettings = useSearchSettings(workspaceId, isAdmin)

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

async function reloadProviders() {
  await queryClient.invalidateQueries({ queryKey: ['ai-providers', workspaceId.value] })
  await queryClient.invalidateQueries({ queryKey: ['ai-status', workspaceId.value] })
}

// ---------------------------------------------------------------- providers

const editing = ref<Provider | 'new' | null>(null)
const form = reactive({ name: '', base_url: '', model: '', api_key: '', clear_key: false, is_default: false })
const saving = ref(false)
const checking = ref<string | null>(null)

function openForm(provider: Provider | 'new') {
  editing.value = provider
  const p = provider === 'new' ? null : provider
  Object.assign(form, {
    name: p?.name ?? '',
    base_url: p?.base_url ?? '',
    model: p?.model ?? '',
    api_key: '',
    clear_key: false,
    is_default: p?.is_default ?? false,
  })
}

async function saveProvider() {
  saving.value = true
  try {
    let saved: Provider
    if (editing.value === 'new') {
      saved = await createProvider(workspaceId.value, {
        name: form.name,
        base_url: form.base_url,
        model: form.model,
        api_key: form.api_key || null,
        is_default: form.is_default,
      })
    } else if (editing.value) {
      saved = await updateProvider(workspaceId.value, editing.value.id, {
        name: form.name,
        base_url: form.base_url,
        model: form.model,
        api_key: form.clear_key ? '' : form.api_key || null,
        ...(form.is_default ? { is_default: true } : {}),
      })
    } else return
    editing.value = null
    await reloadProviders()
    message.success(`已保存「${saved.name}」，可以点「测试连接」检查是否可用`)
  } catch (error) {
    fail(error, '保存失败')
  } finally {
    saving.value = false
  }
}

async function check(provider: Provider) {
  checking.value = provider.id
  try {
    const result = await checkProvider(workspaceId.value, provider.id)
    await reloadProviders()
    if (result.check_ok) message.success('连接正常')
    else message.warning(result.check_message ?? '连接失败')
  } catch (error) {
    fail(error, '测试失败')
  } finally {
    checking.value = null
  }
}

async function setDefault(provider: Provider) {
  try {
    await updateProvider(workspaceId.value, provider.id, { is_default: true })
    await reloadProviders()
  } catch (error) {
    fail(error, '设置失败')
  }
}

async function setEnabled(provider: Provider, enabled: boolean) {
  try {
    await updateProvider(workspaceId.value, provider.id, { enabled })
    await reloadProviders()
  } catch (error) {
    fail(error, '设置失败')
  }
}

async function remove(provider: Provider) {
  try {
    await deleteProvider(workspaceId.value, provider.id)
    await reloadProviders()
  } catch (error) {
    fail(error, '删除失败')
  }
}

// ---------------------------------------------------------------- search

const search = reactive<{ provider: SearchSettingsIn['provider']; base_url: string; api_key: string }>({
  provider: 'none',
  base_url: '',
  api_key: '',
})
const savingSearch = ref(false)
watch(
  () => searchSettings.data.value,
  (value) => {
    if (!value) return
    search.provider = value.provider
    search.base_url = value.base_url ?? ''
    search.api_key = ''
  },
  { immediate: true },
)

async function saveSearch() {
  savingSearch.value = true
  try {
    const saved = await putSearchSettings(workspaceId.value, {
      provider: search.provider,
      base_url: search.provider === 'searxng' ? search.base_url : null,
      api_key: search.api_key || null,
    })
    queryClient.setQueryData(['search-settings', workspaceId.value], saved)
    search.api_key = ''
    message.success('已保存联网搜索设置')
  } catch (error) {
    fail(error, '保存失败')
  } finally {
    savingSearch.value = false
  }
}
</script>

<template>
  <PageHeader title="设置" :trail="[workspace?.name ?? '', '管理']" />
  <NResult v-if="!isAdmin" status="403" title="需要管理员权限" description="只有工作区的所有者和管理员可以修改设置。" />
  <div v-else class="sections">
    <NCard title="AI 模型" data-testid="ai-settings">
      <template #header-extra>
        <NButton type="primary" size="small" @click="openForm('new')">
          <template #icon><IconPlus :size="16" /></template>
          添加模型
        </NButton>
      </template>
      <p class="tp-muted intro">
        支持任何 OpenAI 兼容的 Chat Completions 服务，也可以接入本机的 Ollama、LM Studio。
        API Key 用服务密钥（THINGPRISM_SECRET_KEY）加密后保存，不会再显示；更换服务密钥后需要重新填写。
      </p>
      <NEmpty v-if="providers.isSuccess.value && !providers.data.value?.length" description="还没有配置模型。没有模型时，手动编辑照常可用。" />
      <ul class="providers">
        <li v-for="provider in providers.data.value ?? []" :key="provider.id" class="provider" data-testid="provider">
          <div class="info">
            <div class="line">
              <strong>{{ provider.name }}</strong>
              <NTag v-if="provider.is_default" size="small" type="primary" :bordered="false">默认</NTag>
              <NTag v-if="provider.key_status === 'unreadable'" size="small" type="error" :bordered="false">密钥无法解密，请重新填写</NTag>
              <NTag v-else-if="provider.key_status === 'none'" size="small" :bordered="false">未设置密钥</NTag>
              <span v-else class="tp-muted">密钥 {{ provider.key_hint }}</span>
            </div>
            <div class="tp-muted small">{{ provider.model }} · {{ provider.base_url }}</div>
            <div v-if="provider.checked_at" class="small" :class="provider.check_ok ? 'ok' : 'bad'">
              {{ provider.check_ok ? '连接正常' : provider.check_message }} · {{ formatTime(provider.checked_at) }}
            </div>
          </div>
          <div class="ops">
            <NSwitch :value="provider.enabled" size="small" @update:value="(v: boolean) => setEnabled(provider, v)">
              <template #checked>启用</template>
              <template #unchecked>停用</template>
            </NSwitch>
            <NButton size="small" secondary :loading="checking === provider.id" @click="check(provider)">测试连接</NButton>
            <NButton v-if="!provider.is_default" size="small" quaternary @click="setDefault(provider)">设为默认</NButton>
            <NButton size="small" quaternary @click="openForm(provider)">编辑</NButton>
            <NPopconfirm @positive-click="remove(provider)">
              <template #trigger><NButton size="small" quaternary>删除</NButton></template>
              删除「{{ provider.name }}」？已有对话会保留模型名称。
            </NPopconfirm>
          </div>
        </li>
      </ul>
    </NCard>

    <NCard title="联网搜索" data-testid="search-settings">
      <p class="tp-muted intro">
        搜索只把搜索词发给所选的服务，不抓取各平台站内的内容。没有配置时，仍可以直接粘贴网页链接保存为资料。
      </p>
      <NForm label-placement="top" class="search-form">
        <NFormItem label="搜索服务">
          <NRadioGroup v-model:value="search.provider">
            <NRadioButton value="none">不使用</NRadioButton>
            <NRadioButton value="searxng">SearXNG</NRadioButton>
            <NRadioButton value="brave">Brave Search</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <NFormItem v-if="search.provider === 'searxng'" label="SearXNG 地址">
          <NInput v-model:value="search.base_url" :input-props="{ 'aria-label': 'SearXNG 地址' }" placeholder="https://searx.example.com" />
        </NFormItem>
        <NFormItem v-if="search.provider === 'brave'" label="API Key">
          <NInput
            v-model:value="search.api_key"
            :input-props="{ 'aria-label': 'API Key' }"
            type="password"
            show-password-on="click"
            :placeholder="searchSettings.data.value?.key_hint ? `已保存 ${searchSettings.data.value.key_hint}，留空保持不变` : '填写 Brave Search 的 API Key'"
          />
        </NFormItem>
        <NAlert v-if="searchSettings.data.value?.key_status === 'unreadable'" type="error" :bordered="false" class="alert">
          保存的密钥无法解密（服务密钥可能已更换），请重新填写。
        </NAlert>
        <NButton type="primary" :loading="savingSearch" @click="saveSearch">保存</NButton>
      </NForm>
    </NCard>
  </div>

  <NModal
    :show="editing !== null"
    preset="card"
    :title="editing === 'new' ? '添加模型' : '编辑模型'"
    style="width: min(560px, 94vw)"
    @update:show="(show: boolean) => !show && (editing = null)"
  >
    <NForm label-placement="top">
      <NFormItem label="名称">
        <NInput v-model:value="form.name" :input-props="{ 'aria-label': '名称' }" maxlength="80" placeholder="例如：写作模型" />
      </NFormItem>
      <NFormItem label="服务地址">
        <NInput v-model:value="form.base_url" :input-props="{ 'aria-label': '服务地址' }" placeholder="https://api.example.com/v1" />
      </NFormItem>
      <p class="tp-muted small hint">
        填到 /v1 为止。互联网上的服务需要 HTTPS；本机或局域网的服务可以用 HTTP，例如 Docker 中访问本机 Ollama：http://host.docker.internal:11434/v1
      </p>
      <NFormItem label="模型名称">
        <NInput v-model:value="form.model" :input-props="{ 'aria-label': '模型名称' }" placeholder="例如：qwen3:8b" />
      </NFormItem>
      <NFormItem label="API Key">
        <NInput
          v-model:value="form.api_key"
          :input-props="{ 'aria-label': 'API Key' }"
          type="password"
          show-password-on="click"
          :disabled="form.clear_key"
          :placeholder="editing !== 'new' && editing?.key_hint ? `已保存 ${editing.key_hint}，留空保持不变` : '本地模型可以不填'"
        />
      </NFormItem>
      <NCheckbox v-if="editing !== 'new' && editing?.key_status !== 'none'" v-model:checked="form.clear_key">清除已保存的密钥</NCheckbox>
      <NCheckbox v-if="editing === 'new' || !editing?.is_default" v-model:checked="form.is_default">设为默认模型</NCheckbox>
    </NForm>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="editing = null">取消</NButton>
        <NButton type="primary" :loading="saving" :disabled="!form.name.trim() || !form.base_url.trim() || !form.model.trim()" @click="saveProvider">
          保存
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.sections {
  display: grid;
  gap: 16px;
  max-width: 920px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.providers {
  margin: 0;
  padding: 0;
  list-style: none;
}

.provider {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--tp-border);
}

.info {
  min-width: 0;
}

.line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.small {
  font-size: 12px;
  overflow-wrap: anywhere;
}

.ok {
  color: var(--tp-success);
}

.bad {
  color: var(--tp-warning);
}

.ops {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.search-form {
  max-width: 520px;
}

.alert {
  margin-bottom: 12px;
}

.hint {
  margin: -12px 0 12px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
