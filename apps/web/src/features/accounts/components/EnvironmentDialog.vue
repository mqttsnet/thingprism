<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInputNumber, NModal, NSelect, NSwitch, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { errorText } from '@/shared/api/client'

import { updateEnvironment, useProxies, useRunners, type Account, type EnvironmentUpdate } from '../api'

/**
 * Where the account's browser runs and how it is set up: runner, proxy, language, time zone and
 * window size. Only what a person would set on their own browser.
 */
const props = defineProps<{ workspaceId: string; account: Account | null }>()
const emit = defineEmits<{ close: []; saved: [Account] }>()
const message = useMessage()

const show = computed(() => !!props.account)
const runners = useRunners(() => props.workspaceId, show)
const proxies = useProxies(() => props.workspaceId, show)
const form = ref<EnvironmentUpdate>({
  runner_id: null,
  proxy_id: null,
  locale: 'zh-CN',
  timezone: 'Asia/Shanghai',
  viewport_width: 1280,
  viewport_height: 800,
  block_on_exit_change: false,
})
const saving = ref(false)

const LOCALES = [
  { label: '简体中文（zh-CN）', value: 'zh-CN' },
  { label: '繁体中文（zh-TW）', value: 'zh-TW' },
  { label: '繁体中文（zh-HK）', value: 'zh-HK' },
  { label: 'English (en-US)', value: 'en-US' },
]
const TIMEZONES = ['Asia/Shanghai', 'Asia/Hong_Kong', 'Asia/Taipei', 'Asia/Tokyo', 'Asia/Singapore', 'UTC'].map((z) => ({ label: z, value: z }))

watch(
  () => props.account,
  (a) => {
    if (!a) return
    const e = a.environment
    form.value = {
      runner_id: e.runner_id,
      proxy_id: e.proxy_id,
      locale: e.locale,
      timezone: e.timezone,
      viewport_width: e.viewport_width,
      viewport_height: e.viewport_height,
      block_on_exit_change: e.block_on_exit_change,
    }
  },
  { immediate: true },
)

const runnerOptions = computed(() =>
  (runners.data.value ?? []).map((r) => ({ label: `${r.name}${r.online ? '' : '（离线）'}`, value: r.id })),
)
const proxyOptions = computed(() => [
  { label: '不使用代理（直连）', value: '' },
  ...(proxies.data.value ?? []).map((p) => ({ label: `${p.name} · ${p.host}:${p.port}`, value: p.id })),
])
const movesRunner = computed(() => props.account && form.value.runner_id !== props.account.environment.runner_id)

async function save() {
  if (!props.account) return
  saving.value = true
  try {
    const saved = await updateEnvironment(props.workspaceId, props.account.id, { ...form.value, proxy_id: form.value.proxy_id || null })
    emit('saved', saved)
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NModal :show="show" preset="card" :title="`浏览器环境 · ${account?.name ?? ''}`" style="width: min(560px, 94vw)" @update:show="!$event && emit('close')">
    <NForm label-placement="top" @submit.prevent="save">
      <NFormItem label="执行节点">
        <NSelect v-model:value="form.runner_id" filterable :options="runnerOptions" clearable placeholder="未分配" />
      </NFormItem>
      <NAlert v-if="movesRunner" type="warning" :show-icon="false" class="notice">
        登录状态保存在原来那台机器上，换到新节点后需要重新登录。
      </NAlert>
      <NFormItem label="代理">
        <NSelect filterable :value="form.proxy_id ?? ''" :options="proxyOptions" @update:value="form.proxy_id = $event || null" />
      </NFormItem>
      <div class="row">
        <NFormItem label="语言" class="grow">
          <NSelect v-model:value="form.locale" :options="LOCALES" filterable tag />
        </NFormItem>
        <NFormItem label="时区" class="grow">
          <NSelect v-model:value="form.timezone" :options="TIMEZONES" filterable tag />
        </NFormItem>
      </div>
      <div class="row">
        <NFormItem label="窗口宽度">
          <NInputNumber v-model:value="form.viewport_width" :min="800" :max="2560" :step="10" />
        </NFormItem>
        <NFormItem label="窗口高度">
          <NInputNumber v-model:value="form.viewport_height" :min="600" :max="1600" :step="10" />
        </NFormItem>
      </div>
      <NFormItem label="代理出口变化时">
        <label class="switch">
          <NSwitch v-model:value="form.block_on_exit_change" />
          {{ form.block_on_exit_change ? '停止发布，等人确认' : '照常发布，只做提醒' }}
        </label>
      </NFormItem>
      <div class="actions">
        <NButton @click="emit('close')">取消</NButton>
        <NButton type="primary" attr-type="submit" :loading="saving">保存</NButton>
      </div>
    </NForm>
  </NModal>
</template>

<style scoped>

.row {
  display: flex;
  gap: 12px;
}

.grow {
  flex: 1;
}

.notice {
  margin: -8px 0 12px;
}

.switch {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
