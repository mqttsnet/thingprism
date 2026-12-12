<script setup lang="ts">
import { NButton, NDynamicTags, NForm, NFormItem, NInput, NModal, NSelect, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'

import { createAccount, updateAccount, useProxies, useRunners, type Account } from '../api'

/** Add an account (platform, name, where its browser runs) or edit its name, tags and notes. */
const props = defineProps<{ workspaceId: string; show: boolean; account?: Account | null; isAdmin: boolean }>()
const emit = defineEmits<{ 'update:show': [boolean]; saved: [Account] }>()
const message = useMessage()

const platforms = usePlatforms(() => props.workspaceId)
const runners = useRunners(() => props.workspaceId, () => props.show)
const proxies = useProxies(() => props.workspaceId, () => props.show && props.isAdmin)

const editing = computed(() => !!props.account)
const form = ref({ platform: '', name: '', runner_id: null as string | null, proxy_id: null as string | null, tags: [] as string[], notes: '' })
const saving = ref(false)

watch(
  () => props.show,
  (open) => {
    if (!open) return
    const a = props.account
    form.value = a
      ? { platform: a.platform, name: a.name, runner_id: a.environment.runner_id, proxy_id: a.environment.proxy_id, tags: [...a.tags], notes: a.notes }
      : { platform: '', name: '', runner_id: null, proxy_id: null, tags: [], notes: '' }
    if (!a) {
      const local = runners.data.value?.find((r) => r.kind === 'embedded') ?? runners.data.value?.[0]
      form.value.runner_id = local?.id ?? null
    }
  },
)

watch(
  () => runners.data.value,
  (list) => {
    if (props.show && !editing.value && !form.value.runner_id) {
      form.value.runner_id = (list?.find((r) => r.kind === 'embedded') ?? list?.[0])?.id ?? null
    }
  },
)

// Browser platforms first, then the ones published through official APIs, each under its heading.
const platformOptions = computed(() => {
  const list = platforms.data.value ?? []
  const group = (key: string, label: string, official: boolean) => ({
    type: 'group' as const,
    key,
    label,
    children: list.filter((p) => (p.channel === 'official') === official).map((p) => ({ label: p.name, value: p.id })),
  })
  return [group('browser', '浏览器发布', false), group('official', '官方接口发布', true)].filter((g) => g.children.length)
})
const official = computed(() => platforms.data.value?.find((p) => p.id === form.value.platform)?.channel === 'official')
const runnerOptions = computed(() =>
  (runners.data.value ?? []).map((r) => ({ label: `${r.name}${r.online ? '' : '（离线）'}`, value: r.id })),
)
const proxyOptions = computed(() => [
  { label: '不使用代理（直连）', value: '' },
  ...(proxies.data.value ?? []).map((p) => ({ label: `${p.name} · ${p.host}:${p.port}`, value: p.id })),
])
const valid = computed(() => form.value.name.trim() && (editing.value || form.value.platform))

async function save() {
  saving.value = true
  try {
    const f = form.value
    const saved = props.account
      ? await updateAccount(props.workspaceId, props.account.id, { name: f.name.trim(), tags: f.tags, notes: f.notes })
      : await createAccount(props.workspaceId, {
          platform: f.platform,
          name: f.name.trim(),
          tags: f.tags,
          notes: f.notes,
          runner_id: official.value ? null : f.runner_id,
          proxy_id: official.value ? null : f.proxy_id || null,
        })
    emit('saved', saved)
    emit('update:show', false)
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="editing ? '编辑账号' : '添加平台账号'"
    style="width: min(520px, 94vw)"
    @update:show="emit('update:show', $event)"
  >
    <NForm label-placement="top" @submit.prevent="save">
      <NFormItem v-if="!editing" label="平台" required>
        <NSelect v-model:value="form.platform" :options="platformOptions" filterable placeholder="选择或搜索平台" data-testid="account-platform" />
      </NFormItem>
      <NFormItem label="账号名称" required>
        <NInput v-model:value="form.name" maxlength="80" placeholder="例如：品牌主号、店铺小号" data-testid="account-name" />
      </NFormItem>
      <p v-if="!editing && official" class="tp-muted hint" data-testid="account-official-hint">
        这个平台通过官方接口发布，不需要浏览器、执行节点和代理。添加后点「授权」，在平台页面上允许 ThingPrism 发布。
      </p>
      <template v-if="!editing && !official">
        <NFormItem label="浏览器运行在">
          <NSelect v-model:value="form.runner_id" filterable :options="runnerOptions" placeholder="选择执行节点" />
          <template #feedback>账号的登录状态保存在这台机器的浏览器里。换节点需要重新登录。</template>
        </NFormItem>
        <NFormItem v-if="isAdmin" label="代理">
          <NSelect
            filterable
            :value="form.proxy_id ?? ''"
            :options="proxyOptions"
            @update:value="form.proxy_id = $event || null"
          />
        </NFormItem>
      </template>
      <NFormItem label="标签">
        <NDynamicTags v-model:value="form.tags" :max="20" />
      </NFormItem>
      <NFormItem label="备注">
        <NInput v-model:value="form.notes" type="textarea" maxlength="500" :autosize="{ minRows: 2, maxRows: 4 }" placeholder="例如：绑定的手机号尾号、负责人" />
      </NFormItem>
      <div class="actions">
        <NButton @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" attr-type="submit" :disabled="!valid" :loading="saving" data-testid="account-save">
          {{ editing ? '保存' : '添加' }}
        </NButton>
      </div>
    </NForm>
  </NModal>
</template>

<style scoped>
.hint {
  margin: -8px 0 16px;
  font-size: 13px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
