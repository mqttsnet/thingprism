<script setup lang="ts">
import { IconFileUpload } from '@tabler/icons-vue'
import { NAlert, NButton, NInput, NModal, NSelect, NTag, useMessage, type SelectOption } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { useMembers } from '@/features/members/api'
import { usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import { readText } from '@/shared/lib/csv'

import { COLUMNS, parseAccounts } from '../accountLines'
import { importAccounts, useProxies, useRunners, type Account, type AccountImportResult } from '../api'

/** Paste rows from a spreadsheet (or pick a CSV file) to add many accounts at once. Each row is
 * previewed with what will happen to it; the new accounts are added logged out. */
const props = defineProps<{ show: boolean; workspaceId: string; existing: Account[] }>()
const emit = defineEmits<{ 'update:show': [boolean]; changed: []; login: [] }>()
const message = useMessage()

const LIMIT = 200
const platforms = usePlatforms(() => props.workspaceId)
const proxies = useProxies(() => props.workspaceId)
const runners = useRunners(() => props.workspaceId)
const members = useMembers(() => props.workspaceId)

const text = ref('')
const proxyId = ref<string | null>(null)
const runnerId = ref<string | null>(null)
const saving = ref(false)
const result = ref<AccountImportResult | null>(null)
const file = ref<HTMLInputElement | null>(null)

/** The built-in runner when there is one: accounts on it need no other computer running. */
function defaultRunner() {
  const list = runners.data.value ?? []
  return (list.find((r) => r.kind === 'embedded') ?? list.find((r) => r.online) ?? list[0])?.id ?? null
}

watch(
  () => props.show,
  (open) => {
    if (!open) return
    text.value = ''
    proxyId.value = null
    runnerId.value = defaultRunner()
    result.value = null
  },
)
watch(
  () => runners.data.value,
  () => (runnerId.value ??= defaultRunner()),
)

const proxyOptions = computed<SelectOption[]>(() => [
  { label: '直连（不用代理）', value: '' },
  ...(proxies.data.value ?? []).map((p) => ({ label: `${p.name} · ${p.host}:${p.port}`, value: p.id })),
])
const runnerOptions = computed<SelectOption[]>(() =>
  (runners.data.value ?? []).map((r) => ({ label: `${r.name}${r.online ? '' : '（离线）'}`, value: r.id })),
)

const parsed = computed(() =>
  parseAccounts(text.value, {
    platforms: platforms.data.value ?? [],
    proxies: proxies.data.value ?? [],
    members: members.data.value ?? [],
    runners: runners.data.value ?? [],
    existing: props.existing,
    proxyId: proxyId.value || null,
    runnerId: runnerId.value,
  }),
)
const ready = computed(() => parsed.value.rows.filter((r) => r.account))
const tooMany = computed(() => ready.value.length > LIMIT)

async function pick(event: Event) {
  const input = event.target as HTMLInputElement
  const chosen = input.files?.[0]
  input.value = ''
  if (!chosen) return
  if (chosen.size > 2_000_000) {
    message.error('文件太大了：一次最多导入 200 个账号')
    return
  }
  text.value = await readText(chosen)
}

async function save() {
  saving.value = true
  try {
    result.value = await importAccounts(
      props.workspaceId,
      ready.value.map((r) => r.account!),
    )
    emit('changed')
  } catch (error) {
    message.error(errorText(error, '添加失败'))
  } finally {
    saving.value = false
  }
}

function toLogin() {
  emit('login')
  emit('update:show', false)
}
</script>

<template>
  <NModal :show="show" preset="card" title="批量添加平台账号" style="width: min(920px, 96vw)" @update:show="emit('update:show', $event)">
    <template v-if="!result">
      <p class="tp-muted lead">
        从表格里复制几行粘贴进来，或者选择 CSV 文件。列的顺序是
        <strong>{{ COLUMNS.map((c) => c.label).join('、') }}</strong>，只有平台和名称必填，标签用顿号或逗号隔开。第一行是标题时按标题认列，所以「导出」的文件可以直接导入。
      </p>
      <NInput
        v-model:value="text"
        type="textarea"
        :autosize="{ minRows: 5, maxRows: 12 }"
        :placeholder="'抖音\t美食号\tdy_001\t美食、重点\t工作日更新\n快手\t家居号'"
        data-testid="account-import-text"
      />
      <div class="options">
        <NButton size="small" secondary @click="file?.click()">
          <template #icon><IconFileUpload :size="16" /></template>
          选择 CSV 文件
        </NButton>
        <input ref="file" type="file" accept=".csv,.tsv,.txt,text/csv,text/plain" hidden data-testid="account-import-file" @change="pick" />
        <span class="tp-muted">没写执行节点的</span>
        <NSelect v-model:value="runnerId" :options="runnerOptions" size="small" class="pick" placeholder="默认节点" />
        <span class="tp-muted">没写代理的</span>
        <NSelect
          :value="proxyId ?? ''"
          :options="proxyOptions"
          size="small"
          class="pick wide"
          @update:value="(v: string) => (proxyId = v || null)"
        />
      </div>

      <div v-if="parsed.rows.length" class="scroll">
        <table class="table" data-testid="account-import-preview">
          <thead>
            <tr>
              <th>行</th>
              <th>平台</th>
              <th>名称</th>
              <th>平台 ID</th>
              <th>标签</th>
              <th>代理</th>
              <th>负责人</th>
              <th />
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in parsed.rows" :key="r.row" :class="{ skip: !r.account }">
              <td class="tp-muted">{{ r.row }}</td>
              <td>{{ r.shown.platform }}</td>
              <td>{{ r.shown.name }}</td>
              <td>{{ r.shown.uid }}</td>
              <td>{{ r.shown.tags.join('、') }}</td>
              <td>{{ r.shown.proxy || (r.account?.proxy_id ? '（默认代理）' : '') }}</td>
              <td>{{ r.shown.owner }}</td>
              <td>
                <NTag v-if="r.account" type="success" size="small">可以添加</NTag>
                <span v-else class="problem">{{ r.problem }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <NAlert v-if="tooMany" type="warning" :show-icon="false" class="notice">一次最多添加 {{ LIMIT }} 个账号，请分几次粘贴。</NAlert>
      <div class="actions">
        <span class="tp-muted small">
          {{ parsed.rows.length ? `可以添加 ${ready.length} 个，${parsed.rows.length - ready.length} 行不添加` : '' }}
          <template v-if="parsed.titled">（按第一行的标题认列）</template>
        </span>
        <NButton @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :disabled="!ready.length || tooMany" :loading="saving" data-testid="account-import-save" @click="save">
          添加 {{ ready.length }} 个账号
        </NButton>
      </div>
    </template>

    <template v-else>
      <NAlert type="success" :show-icon="false" class="notice" data-testid="account-import-done">
        已添加 {{ result.created.length }} 个账号。新账号还没有登录：在列表里逐个点「登录」，用平台 App 扫码或输入验证码。
      </NAlert>
      <NAlert v-if="result.skipped.length" type="warning" :show-icon="false" class="notice">
        {{ result.skipped.length }} 个没有添加：{{ result.skipped.map((s) => `${s.name || '（没有名称）'}（${s.reason}）`).join('、') }}
      </NAlert>
      <div class="actions">
        <NButton @click="emit('update:show', false)">完成</NButton>
        <NButton v-if="result.created.length" type="primary" data-testid="account-import-login" @click="toLogin">去登录这些账号</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.lead {
  margin: 0 0 10px;
  font-size: 13px;
  line-height: 1.7;
}

.options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 10px 0;
  font-size: 13px;
}

.pick {
  width: 150px;
}

.pick.wide {
  width: 240px;
}

.scroll {
  max-height: 340px;
  overflow: auto;
}

.table {
  width: 100%;
  margin: 8px 0;
  border-collapse: collapse;
  font-size: 13px;
}

.table th {
  position: sticky;
  top: 0;
  padding: 4px 8px;
  border-bottom: 1px solid var(--tp-border);
  background: var(--tp-surface);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}

.table td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  word-break: break-all;
}

.table tr.skip td {
  opacity: 0.75;
}

.problem {
  color: var(--tp-warning);
  font-size: 12px;
}

.small {
  font-size: 12px;
}

.notice {
  margin-bottom: 10px;
  font-size: 13px;
}

.actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.actions .small {
  margin-right: auto;
}
</style>
