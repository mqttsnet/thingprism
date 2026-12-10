<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconExternalLink, IconPlus, IconRefresh, IconRoute } from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NCard,
  NCheckbox,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSkeleton,
  NSwitch,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'

import {
  checkProvider,
  createProvider,
  deleteProvider,
  listModels,
  updateProvider,
  useProviders,
  type Provider,
} from '../api'
import { PRESETS, presetFor, PROTOCOL_HINTS, PROTOCOL_LABELS, THINGROUTE, type ProviderPreset, type Protocol } from '../presets'

/**
 * Model services of the workspace. The first visit offers ThingRoute (one key, many models, both
 * protocols); any other OpenAI- or Anthropic-compatible service can be added the same way. One
 * service may offer several models: members pick among them in a conversation.
 */
const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const queryClient = useQueryClient()
const providers = useProviders(workspaceId, isAdmin)
const items = computed(() => providers.data.value ?? [])

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

async function reload() {
  await queryClient.invalidateQueries({ queryKey: ['ai-providers', workspaceId.value] })
  await queryClient.invalidateQueries({ queryKey: ['ai-status', workspaceId.value] })
}

// ---------------------------------------------------------------- the form (new or edit)

const editing = ref<Provider | 'new' | null>(null)
const preset = ref<ProviderPreset>(THINGROUTE)
const form = reactive({
  name: '',
  protocol: 'openai' as Protocol,
  base_url: '',
  api_key: '',
  clear_key: false,
  model: '',
  models: [] as string[],
  is_default: false,
})
const available = ref<string[]>([])
const fetching = ref(false)
const fetchError = ref('')
const saving = ref(false)

function open(target: Provider | 'new', start: ProviderPreset = THINGROUTE) {
  editing.value = target
  available.value = []
  fetchError.value = ''
  if (target === 'new') {
    choosePreset(start)
    Object.assign(form, { api_key: '', clear_key: false, model: '', models: [], is_default: items.value.length === 0 })
  } else {
    preset.value = presetFor(target.base_url)
    Object.assign(form, {
      name: target.name,
      protocol: target.protocol,
      base_url: target.base_url,
      api_key: '',
      clear_key: false,
      model: target.model,
      models: [...target.models],
      is_default: target.is_default,
    })
  }
}

function choosePreset(next: ProviderPreset) {
  const previousName = preset.value.name
  preset.value = next
  if (!next.protocols.includes(form.protocol)) form.protocol = next.protocols[0]!
  form.base_url = next.baseUrls[form.protocol] ?? ''
  if (!form.name || form.name === previousName) form.name = next.key === 'custom' ? '' : next.name
  available.value = []
  fetchError.value = ''
}

watch(
  () => form.protocol,
  (protocol, previous) => {
    const known = preset.value.baseUrls[protocol]
    // Follow the preset's address for the protocol, unless the administrator typed their own.
    if (known && (!form.base_url || form.base_url === preset.value.baseUrls[previous])) form.base_url = known
  },
)

const keyPlaceholder = computed(() => {
  if (editing.value !== 'new' && editing.value?.key_hint) return `已保存 ${editing.value.key_hint}，留空保持不变`
  return preset.value.keyRequired ? '粘贴 API Key' : '不需要密钥可以不填'
})

/** Every model to show in the pickers: fetched ones, chosen ones, and the current default. */
const modelOptions = computed(() =>
  [...new Set([...form.models, ...available.value, ...(form.model ? [form.model] : [])])].map((m) => ({ label: m, value: m })),
)
const defaultOptions = computed(() => form.models.map((m) => ({ label: m, value: m })))

watch(
  () => [...form.models],
  (models) => {
    if (!models.includes(form.model)) form.model = models[0] ?? ''
  },
)

async function fetchModels() {
  fetching.value = true
  fetchError.value = ''
  try {
    available.value = await listModels(workspaceId.value, {
      protocol: form.protocol,
      base_url: form.base_url,
      api_key: form.api_key || null,
      provider_id: editing.value !== 'new' && editing.value ? editing.value.id : null,
    })
    if (!available.value.length) fetchError.value = '服务没有返回任何模型，请直接输入模型名称'
    else message.success(`找到 ${available.value.length} 个模型，选择要在对话里使用的`)
  } catch (error) {
    fetchError.value = error instanceof ApiError ? error.message : '获取失败'
  } finally {
    fetching.value = false
  }
}

const canSave = computed(
  () =>
    form.name.trim() &&
    form.base_url.trim() &&
    form.model &&
    (editing.value !== 'new' || !preset.value.keyRequired || form.api_key.trim()),
)

async function save() {
  saving.value = true
  try {
    let saved: Provider
    const models = form.models.filter((m) => m !== form.model)
    if (editing.value === 'new') {
      saved = await createProvider(workspaceId.value, {
        name: form.name,
        protocol: form.protocol,
        base_url: form.base_url,
        model: form.model,
        models,
        api_key: form.api_key || null,
        is_default: form.is_default,
      })
    } else if (editing.value) {
      saved = await updateProvider(workspaceId.value, editing.value.id, {
        name: form.name,
        protocol: form.protocol,
        base_url: form.base_url,
        model: form.model,
        models,
        api_key: form.clear_key ? '' : form.api_key || null,
        ...(form.is_default ? { is_default: true } : {}),
      })
    } else return
    editing.value = null
    await reload()
    message.success(`已保存「${saved.name}」，正在测试连接…`)
    await check(saved)
  } catch (error) {
    fail(error, '保存失败')
  } finally {
    saving.value = false
  }
}

// ---------------------------------------------------------------- list actions

const checking = ref<string | null>(null)

async function check(provider: Provider) {
  checking.value = provider.id
  try {
    const result = await checkProvider(workspaceId.value, provider.id)
    await reload()
    if (result.check_ok) message.success(`「${result.name}」连接正常`)
    else message.warning(result.check_message ?? '连接失败')
  } catch (error) {
    fail(error, '测试失败')
  } finally {
    checking.value = null
  }
}

async function change(provider: Provider, body: { is_default?: boolean; enabled?: boolean }) {
  try {
    await updateProvider(workspaceId.value, provider.id, body)
    await reload()
  } catch (error) {
    fail(error, '设置失败')
  }
}

async function remove(provider: Provider) {
  try {
    await deleteProvider(workspaceId.value, provider.id)
    await reload()
  } catch (error) {
    fail(error, '删除失败')
  }
}
</script>

<template>
  <div class="stack" data-testid="ai-settings">
    <NSkeleton v-if="providers.isPending.value" text :repeat="4" />

    <NCard v-else-if="!items.length" class="hero" data-testid="thingroute-onboarding">
      <div class="hero-body">
        <span class="tp-badge hero-icon"><IconRoute :size="26" stroke="1.6" /></span>
        <div class="hero-text">
          <h2>接入 ThingRoute <NTag size="small" type="primary" :bordered="false">推荐</NTag></h2>
          <p class="tp-muted">{{ THINGROUTE.description }} 只需要一个 API Key，就能在对话里切换不同模型。</p>
          <div class="hero-actions">
            <NButton type="primary" @click="open('new', THINGROUTE)">使用 ThingRoute</NButton>
            <NButton tag="a" :href="THINGROUTE.keyUrl" target="_blank" rel="noopener" secondary>
              获取 API Key
              <template #icon><IconExternalLink :size="16" /></template>
            </NButton>
            <NButton quaternary @click="open('new', PRESETS.find((p) => p.key === 'custom')!)">使用其他服务</NButton>
          </div>
        </div>
      </div>
      <p class="tp-muted small note">没有配置模型时，手动编辑和其他功能照常可用。</p>
    </NCard>

    <template v-else>
      <div class="toolbar">
        <span class="tp-muted">API Key 用服务密钥（THINGPRISM_SECRET_KEY）加密保存，不会再显示。</span>
        <NButton type="primary" @click="open('new')">
          <template #icon><IconPlus :size="16" /></template>
          添加模型服务
        </NButton>
      </div>
      <NCard v-for="provider in items" :key="provider.id" class="provider" data-testid="provider" size="small">
        <div class="provider-head">
          <div class="title">
            <strong>{{ provider.name }}</strong>
            <NTag size="small" :bordered="false">{{ PROTOCOL_LABELS[provider.protocol] }}</NTag>
            <NTag v-if="provider.is_default" size="small" type="primary" :bordered="false">默认</NTag>
            <NTag v-if="!provider.enabled" size="small" type="warning" :bordered="false">已停用</NTag>
          </div>
          <NSwitch
            :value="provider.enabled"
            size="small"
            :aria-label="`${provider.enabled ? '停用' : '启用'}${provider.name}`"
            @update:value="(enabled: boolean) => change(provider, { enabled })"
          >
            <template #checked>启用</template>
            <template #unchecked>停用</template>
          </NSwitch>
        </div>
        <div class="tp-muted small">{{ provider.base_url }}</div>
        <div class="models">
          <NTag v-for="model in provider.models" :key="model" size="small" :type="model === provider.model ? 'info' : 'default'" :bordered="false">
            {{ model }}<template v-if="model === provider.model"> · 默认</template>
          </NTag>
        </div>
        <div class="status small">
          <NTag v-if="provider.key_status === 'unreadable'" size="small" type="error" :bordered="false">密钥无法解密，请重新填写</NTag>
          <span v-else-if="provider.key_status === 'none'" class="tp-muted">未设置密钥</span>
          <span v-else class="tp-muted">密钥 {{ provider.key_hint }}</span>
          <span v-if="provider.checked_at" :class="provider.check_ok ? 'ok' : 'bad'">
            {{ provider.check_ok ? '连接正常' : provider.check_message }} · {{ formatTime(provider.checked_at) }}
          </span>
        </div>
        <div class="ops">
          <NButton size="small" secondary :loading="checking === provider.id" @click="check(provider)">测试连接</NButton>
          <NButton v-if="!provider.is_default" size="small" quaternary @click="change(provider, { is_default: true })">设为默认</NButton>
          <NButton size="small" quaternary @click="open(provider)">编辑</NButton>
          <NPopconfirm @positive-click="remove(provider)">
            <template #trigger><NButton size="small" quaternary>删除</NButton></template>
            删除「{{ provider.name }}」？已有对话会保留模型名称。
          </NPopconfirm>
        </div>
      </NCard>
    </template>
  </div>

  <NModal
    :show="editing !== null"
    preset="card"
    :title="editing === 'new' ? '添加模型服务' : '编辑模型服务'"
    style="width: min(640px, 96vw)"
    @update:show="(show: boolean) => !show && (editing = null)"
  >
    <NForm label-placement="top">
      <NFormItem label="服务商">
        <div class="presets" role="radiogroup" aria-label="服务商">
          <button
            v-for="item in PRESETS"
            :key="item.key"
            type="button"
            role="radio"
            class="preset"
            :class="{ active: preset.key === item.key }"
            :aria-checked="preset.key === item.key"
            @click="choosePreset(item)"
          >
            <strong>{{ item.name }}</strong>
            <NTag v-if="item.recommended" size="tiny" type="primary" :bordered="false">推荐</NTag>
          </button>
        </div>
      </NFormItem>
      <p class="tp-muted small hint">
        {{ preset.description }}
        <a v-if="preset.keyUrl" :href="preset.keyUrl" target="_blank" rel="noopener">获取 API Key</a>
        <a v-if="preset.docsUrl" :href="preset.docsUrl" target="_blank" rel="noopener">接入文档</a>
      </p>
      <NFormItem label="接口协议">
        <NRadioGroup v-model:value="form.protocol" name="protocol">
          <NRadioButton v-for="protocol in preset.protocols" :key="protocol" :value="protocol">
            {{ PROTOCOL_LABELS[protocol] }}
          </NRadioButton>
        </NRadioGroup>
      </NFormItem>
      <p class="tp-muted small hint">{{ PROTOCOL_HINTS[form.protocol] }}</p>
      <NFormItem label="名称">
        <NInput v-model:value="form.name" :input-props="{ 'aria-label': '名称' }" maxlength="80" placeholder="例如：写作模型" />
      </NFormItem>
      <NFormItem label="服务地址">
        <NInput
          v-model:value="form.base_url"
          :input-props="{ 'aria-label': '服务地址' }"
          :placeholder="form.protocol === 'anthropic' ? 'https://api.example.com' : 'https://api.example.com/v1'"
        />
      </NFormItem>
      <p class="tp-muted small hint">
        {{ form.protocol === 'anthropic' ? '填到域名为止，请求发往 /v1/messages。' : '填到 /v1 为止，请求发往 /chat/completions。' }}
        互联网上的服务需要 HTTPS；本机或局域网的服务可以用 HTTP。
      </p>
      <NFormItem label="API Key">
        <NInput
          v-model:value="form.api_key"
          :input-props="{ 'aria-label': 'API Key' }"
          type="password"
          show-password-on="click"
          :disabled="form.clear_key"
          :placeholder="keyPlaceholder"
        />
      </NFormItem>
      <NCheckbox v-if="editing !== 'new' && editing?.key_status !== 'none'" v-model:checked="form.clear_key" class="check">清除已保存的密钥</NCheckbox>

      <NFormItem label="可用模型">
        <div class="model-row">
          <NSelect
            v-model:value="form.models"
            multiple
            filterable
            tag
            :options="modelOptions"
            :input-props="{ 'aria-label': '可用模型' }"
            placeholder="点「获取模型」从服务读取，或直接输入模型名称后回车"
          />
          <NButton secondary :loading="fetching" :disabled="!form.base_url.trim()" @click="fetchModels">
            <template #icon><IconRefresh :size="16" /></template>
            获取模型
          </NButton>
        </div>
      </NFormItem>
      <NAlert v-if="fetchError" type="warning" :bordered="false" class="alert">{{ fetchError }}</NAlert>
      <NFormItem label="默认模型">
        <NSelect
          v-model:value="form.model"
          :options="defaultOptions"
          :input-props="{ 'aria-label': '默认模型' }"
          placeholder="先在上面选择可用模型"
          :disabled="!form.models.length"
        />
      </NFormItem>
      <NCheckbox v-if="editing === 'new' || !editing?.is_default" v-model:checked="form.is_default" class="check">
        设为工作区默认服务
      </NCheckbox>
    </NForm>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="editing = null">取消</NButton>
        <NButton type="primary" :loading="saving" :disabled="!canSave" @click="save">保存并测试</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.stack {
  display: grid;
  gap: 16px;
}

.hero-body {
  display: flex;
  gap: 20px;
  align-items: flex-start;
}

.hero-icon {
  flex: none;
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
}

h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 6px;
  font-size: 18px;
}

.hero-text p {
  margin: 0 0 16px;
  line-height: 1.7;
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.note {
  margin: 16px 0 0;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}

.provider-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 4px;
}

.title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.models {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 10px 0;
}

.status {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.ops {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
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

.presets {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 8px;
  width: 100%;
}

.preset strong {
  white-space: nowrap;
}

.preset {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  cursor: pointer;
}

.preset.active {
  border-color: var(--tp-primary);
  background: var(--tp-primary-soft);
}

.preset:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.hint {
  margin: -12px 0 12px;
}

.hint a {
  margin-left: 8px;
  color: var(--tp-secondary);
}

.model-row {
  display: flex;
  gap: 8px;
  width: 100%;
}

.model-row > :first-child {
  flex: 1;
  min-width: 0;
}

.alert {
  margin: -8px 0 16px;
}

.check {
  margin-bottom: 12px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
