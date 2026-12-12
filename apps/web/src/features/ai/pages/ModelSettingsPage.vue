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
  NTransfer,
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
  getProviderModels,
  listModels,
  refreshProviderModels,
  updateProvider,
  useProviders,
  type Provider,
} from '../api'
import { PRESETS, presetFor, PROTOCOL_HINTS, PROTOCOL_LABELS, THINGROUTE, type ProviderPreset, type Protocol } from '../presets'

/**
 * Model services of the workspace. The first visit offers ThingRoute (one key, many models, both
 * protocols); any other OpenAI- or Anthropic-compatible service can be added the same way. A service
 * offers every model it lists (the default) or the ones chosen here; members pick among them in a
 * conversation. The list a service returned is kept on the server, so editing shows it again at once
 * and refreshes it in the background when it is more than a day old.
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
  /** Offer every model the service lists, or only `picked`. */
  all_models: true,
  /** The models chosen one by one, the default among them. */
  picked: [] as string[],
  is_default: false,
})
/** The models the service lists, as last read. */
const catalog = ref<string[]>([])
const catalogAt = ref<string | null>(null)
/** The list was read in this form with what is typed in it: it is saved with the service. */
const catalogFromForm = ref(false)
/** Names typed by hand that the service did not list. */
const typed = ref<string[]>([])
const typedName = ref('')
const fetching = ref(false)
const fetchError = ref('')
const saving = ref(false)

function resetCatalog() {
  catalog.value = []
  catalogAt.value = null
  catalogFromForm.value = false
  fetchError.value = ''
}

function open(target: Provider | 'new', start: ProviderPreset = THINGROUTE) {
  editing.value = target
  resetCatalog()
  typed.value = []
  typedName.value = ''
  if (target === 'new') {
    choosePreset(start)
    Object.assign(form, {
      api_key: '',
      clear_key: false,
      model: '',
      all_models: true,
      picked: [],
      is_default: items.value.length === 0,
    })
  } else {
    preset.value = presetFor(target.base_url)
    Object.assign(form, {
      name: target.name,
      protocol: target.protocol,
      base_url: target.base_url,
      api_key: '',
      clear_key: false,
      model: target.model,
      all_models: target.all_models,
      picked: [target.model, ...target.selected_models],
      is_default: target.is_default,
    })
    void loadCatalog(target)
  }
}

/** Show the saved list at once; read it again with the saved key when it is missing or old. */
async function loadCatalog(target: Provider) {
  try {
    const saved = await getProviderModels(workspaceId.value, target.id)
    if (editing.value !== target) return
    showCatalog(saved.models, saved.fetched_at, saved.error)
    if (!saved.stale) return
    fetching.value = true
    const fresh = await refreshProviderModels(workspaceId.value, target.id)
    if (editing.value !== target || catalogFromForm.value) return
    showCatalog(fresh.models, fresh.fetched_at, fresh.error)
  } catch (error) {
    if (editing.value === target) fetchError.value = error instanceof ApiError ? error.message : '读取模型列表失败'
  } finally {
    fetching.value = false
  }
}

function showCatalog(models: string[], at: string | null, error: string | null) {
  catalog.value = models
  catalogAt.value = at
  fetchError.value = error ?? ''
}

function choosePreset(next: ProviderPreset) {
  const previousName = preset.value.name
  preset.value = next
  if (!next.protocols.includes(form.protocol)) form.protocol = next.protocols[0]!
  form.base_url = next.baseUrls[form.protocol] ?? ''
  if (!form.name || form.name === previousName) form.name = next.key === 'custom' ? '' : next.name
  resetCatalog()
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

/** The saved service, unless the form now points elsewhere or uses another key. */
const savedService = computed(() => {
  const target = editing.value
  if (!target || target === 'new') return null
  const same =
    form.base_url.trim() === target.base_url && form.protocol === target.protocol && !form.api_key.trim() && !form.clear_key
  return same ? target : null
})

/** Everything that can be chosen: the listed models, names typed by hand, and the chosen ones. */
const transferOptions = computed(() =>
  [...new Set([...catalog.value, ...typed.value, ...form.picked])].map((m) => ({ label: m, value: m })),
)
const defaultOptions = computed(() => {
  const names = form.all_models ? [...new Set([...(form.model ? [form.model] : []), ...catalog.value])] : form.picked
  return names.map((m) => ({ label: m, value: m }))
})

watch(
  () => [...form.picked],
  (picked) => {
    if (!form.all_models && !picked.includes(form.model)) form.model = picked[0] ?? ''
  },
)

watch(
  () => form.all_models,
  (all) => {
    if (all) return
    if (form.model && !form.picked.includes(form.model)) form.picked = [form.model, ...form.picked]
    // Choosing one by one needs the list: read it if it was never read here.
    if (!catalog.value.length && !fetching.value && form.base_url.trim()) void fetchModels(true)
  },
)

function addTyped() {
  const name = typedName.value.trim()
  if (!name) return
  if (!typed.value.includes(name) && !catalog.value.includes(name)) typed.value = [...typed.value, name]
  if (!form.picked.includes(name)) form.picked = [...form.picked, name]
  typedName.value = ''
}

/** Read the service's models: the saved service with its saved key, or what the form says now. */
async function fetchModels(quiet = false) {
  fetching.value = true
  fetchError.value = ''
  try {
    const saved = savedService.value
    if (saved) {
      const fresh = await refreshProviderModels(workspaceId.value, saved.id)
      showCatalog(fresh.models, fresh.fetched_at, fresh.error)
      catalogFromForm.value = false
      if (fresh.error) return
    } else {
      catalog.value = await listModels(workspaceId.value, {
        protocol: form.protocol,
        base_url: form.base_url,
        api_key: form.api_key || null,
        provider_id: editing.value !== 'new' && editing.value && !form.clear_key ? editing.value.id : null,
      })
      catalogAt.value = new Date().toISOString()
      catalogFromForm.value = true
    }
    if (!catalog.value.length) fetchError.value = '服务没有返回任何模型，请选「指定模型」并手动输入模型名称'
    else if (!quiet) message.success(`找到 ${catalog.value.length} 个模型`)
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
    // Choosing every model keeps the earlier choice for when the administrator switches back.
    const chosen = form.all_models ? {} : { models: form.picked.filter((m) => m !== form.model) }
    const listed = catalogFromForm.value ? { catalog: catalog.value } : {}
    if (editing.value === 'new') {
      saved = await createProvider(workspaceId.value, {
        name: form.name,
        protocol: form.protocol,
        base_url: form.base_url,
        model: form.model,
        all_models: form.all_models,
        ...chosen,
        ...listed,
        api_key: form.api_key || null,
        is_default: form.is_default,
      })
    } else if (editing.value) {
      saved = await updateProvider(workspaceId.value, editing.value.id, {
        name: form.name,
        protocol: form.protocol,
        base_url: form.base_url,
        model: form.model,
        all_models: form.all_models,
        ...chosen,
        ...listed,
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

/** Chosen models shown on a service's card; the rest are counted. */
const SHOWN_MODELS = 12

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
          <NTag size="small" type="info" :bordered="false">{{ provider.model }} · 默认</NTag>
          <template v-if="provider.all_models">
            <NTag size="small" :bordered="false">
              全部模型{{ provider.catalog_count ? ` · ${provider.catalog_count} 个` : '' }}
            </NTag>
          </template>
          <template v-else>
            <NTag v-for="model in provider.models.slice(1, SHOWN_MODELS + 1)" :key="model" size="small" :bordered="false">
              {{ model }}
            </NTag>
            <span v-if="provider.models.length > SHOWN_MODELS + 1" class="tp-muted small">
              等 {{ provider.models.length }} 个
            </span>
          </template>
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
        <div class="models-field">
          <div class="model-row">
            <NRadioGroup v-model:value="form.all_models" name="all-models">
              <NRadioButton :value="true">全部模型</NRadioButton>
              <NRadioButton :value="false">指定模型</NRadioButton>
            </NRadioGroup>
            <NButton secondary :loading="fetching" :disabled="!form.base_url.trim()" @click="fetchModels()">
              <template #icon><IconRefresh :size="16" /></template>
              {{ catalog.length ? '刷新列表' : '获取模型' }}
            </NButton>
          </div>
          <p class="tp-muted small catalog-note" data-testid="catalog-note">
            <template v-if="catalog.length">
              服务提供 {{ catalog.length }} 个模型<template v-if="catalogAt">，读取于 {{ formatTime(catalogAt) }}</template>。
            </template>
            <template v-else-if="fetching">正在读取服务提供的模型…</template>
            <template v-else>还没有读取模型列表，点「获取模型」从服务读取。</template>
            <template v-if="form.all_models">
              成员可以在对话里选用其中任何一个，服务以后新增的模型也会自动出现；服务不提供列表时只能用默认模型。
            </template>
          </p>
          <template v-if="!form.all_models">
            <NTransfer
              v-model:value="form.picked"
              :options="transferOptions"
              source-filterable
              target-filterable
              virtual-scroll
              source-title="服务提供的模型"
              target-title="已选"
              source-filter-placeholder="搜索模型"
              target-filter-placeholder="搜索已选"
              select-all-text="全选"
              clear-text="清空"
              class="transfer"
              data-testid="model-transfer"
            />
            <div class="model-row">
              <NInput
                v-model:value="typedName"
                :input-props="{ 'aria-label': '手动添加模型' }"
                placeholder="列表里没有的模型，输入名称后回车"
                maxlength="200"
                @keydown.enter.prevent="addTyped"
              />
              <NButton secondary :disabled="!typedName.trim()" @click="addTyped">添加</NButton>
            </div>
          </template>
        </div>
      </NFormItem>
      <NAlert v-if="fetchError" type="warning" :bordered="false" class="alert">{{ fetchError }}</NAlert>
      <NFormItem label="默认模型">
        <NSelect
          v-model:value="form.model"
          :options="defaultOptions"
          filterable
          :tag="form.all_models"
          :input-props="{ 'aria-label': '默认模型' }"
          :placeholder="form.all_models ? '搜索或输入模型名称' : '先在上面选择模型'"
          :disabled="!form.all_models && !form.picked.length"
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

.models-field {
  display: grid;
  gap: 10px;
  width: 100%;
}

.model-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
}

.model-row > .n-input {
  flex: 1;
  min-width: 0;
}

.catalog-note {
  margin: 0;
  line-height: 1.6;
}

.transfer {
  height: 320px;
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
