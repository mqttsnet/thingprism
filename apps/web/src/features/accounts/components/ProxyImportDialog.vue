<script setup lang="ts">
import { NAlert, NButton, NDynamicTags, NInput, NModal, NProgress, NRadioButton, NRadioGroup, NTag, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { errorText } from '@/shared/api/client'

import { checkProxy, deleteProxy, importProxies, type Proxy } from '../api'
import { parseProxyLines, type ProxyKind } from '../proxyLines'

/** Paste many proxies at once: read the lines, save the good ones, check them all, drop the dead ones. */
const props = defineProps<{ show: boolean; workspaceId: string; existing: Proxy[] }>()
const emit = defineEmits<{ 'update:show': [boolean]; changed: [] }>()
const message = useMessage()

const text = ref('')
const kind = ref<ProxyKind>('http')
const tags = ref<string[]>([])
const step = ref<'paste' | 'check'>('paste')
const saving = ref(false)
const created = ref<Proxy[]>([])
const skipped = ref<{ address: string; reason: string }[]>([])
const checked = ref<Record<string, Proxy>>({})
const checking = ref(false)
const removing = ref(false)

watch(
  () => props.show,
  (open) => {
    if (!open) return
    text.value = ''
    tags.value = []
    step.value = 'paste'
    created.value = []
    skipped.value = []
    checked.value = {}
  },
)

const saved = computed(() => new Set(props.existing.map((p) => [p.kind, p.host.toLowerCase(), p.port, p.username ?? ''].join('|'))))
const lines = computed(() =>
  parseProxyLines(text.value, kind.value).map((l) => {
    if (l.error) return { ...l, state: l.error, ok: false }
    if (l.duplicate) return { ...l, state: '和前面的行重复', ok: false }
    const p = l.proxy!
    if (saved.value.has([p.kind, p.host.toLowerCase(), p.port, p.username ?? ''].join('|'))) return { ...l, state: '已经有这个代理', ok: false }
    return { ...l, state: '', ok: true }
  }),
)
const ready = computed(() => lines.value.filter((l) => l.ok))

async function save() {
  saving.value = true
  try {
    const result = await importProxies(
      props.workspaceId,
      ready.value.map((l) => ({ ...l.proxy!, tags: tags.value })),
    )
    created.value = result.created
    skipped.value = result.skipped
    step.value = 'check'
    emit('changed')
    void checkAll()
  } catch (error) {
    message.error(errorText(error, '导入失败'))
  } finally {
    saving.value = false
  }
}

/** Check the new proxies three at a time: each check waits on a remote address. */
async function checkAll() {
  checking.value = true
  const queue = [...created.value]
  const worker = async () => {
    for (let p = queue.shift(); p; p = queue.shift()) {
      let result: Proxy
      try {
        result = await checkProxy(props.workspaceId, p.id)
      } catch (error) {
        result = { ...p, check: { ...p.check, error: errorText(error, '检测失败') } }
      }
      // Merge after the await: the other workers have written their results meanwhile.
      checked.value = { ...checked.value, [p.id]: result }
    }
  }
  await Promise.all([worker(), worker(), worker()])
  checking.value = false
  emit('changed')
}

const done = computed(() => Object.keys(checked.value).length)
const failed = computed(() => created.value.filter((p) => checked.value[p.id]?.check.error))

async function removeFailed() {
  removing.value = true
  const ids = failed.value.map((p) => p.id)
  try {
    for (const id of ids) await deleteProxy(props.workspaceId, id)
    created.value = created.value.filter((p) => !ids.includes(p.id))
    message.success(`已删除 ${ids.length} 个不可用的代理`)
  } catch (error) {
    message.error(errorText(error, '删除失败'))
  } finally {
    removing.value = false
    emit('changed')
  }
}
</script>

<template>
  <NModal :show="show" preset="card" title="批量导入代理" style="width: min(760px, 96vw)" @update:show="emit('update:show', $event)">
    <template v-if="step === 'paste'">
      <p class="tp-muted lead">
        每行一个，常见写法都可以：<code>主机:端口</code>、<code>主机:端口:用户名:密码</code>、<code>用户名:密码@主机:端口</code>、
        <code>http://用户名:密码@主机:端口</code>，或从表格复制的「主机 端口 用户名 密码」。以 # 开头的行会跳过。
      </p>
      <NInput
        v-model:value="text"
        type="textarea"
        :autosize="{ minRows: 5, maxRows: 12 }"
        placeholder="203.0.113.7:8080:user:password"
        class="mono"
        data-testid="proxy-import-text"
      />
      <div class="options">
        <span class="tp-muted">没写类型的行按</span>
        <NRadioGroup v-model:value="kind" size="small">
          <NRadioButton value="http">HTTP</NRadioButton>
          <NRadioButton value="https">HTTPS</NRadioButton>
          <NRadioButton value="socks5">SOCKS5</NRadioButton>
        </NRadioGroup>
        <span class="tp-muted">标签</span>
        <NDynamicTags v-model:value="tags" :max="20" />
      </div>
      <table v-if="lines.length" class="table" data-testid="proxy-import-preview">
        <thead>
          <tr>
            <th>行</th>
            <th>地址</th>
            <th>用户名</th>
            <th />
          </tr>
        </thead>
        <tbody>
          <tr v-for="l in lines" :key="l.line" :class="{ skip: !l.ok }">
            <td class="tp-muted">{{ l.line }}</td>
            <td class="mono">{{ l.proxy ? `${l.proxy.kind}://${l.proxy.host}:${l.proxy.port}` : l.text }}</td>
            <td>{{ l.proxy?.username ?? '' }}</td>
            <td>
              <NTag v-if="l.ok" type="success" size="small">可导入</NTag>
              <span v-else class="tp-muted small">{{ l.state }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="actions">
        <span class="tp-muted small">{{ lines.length ? `可导入 ${ready.length} 个，跳过 ${lines.length - ready.length} 个` : '' }}</span>
        <NButton @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :disabled="!ready.length" :loading="saving" data-testid="proxy-import-save" @click="save">
          导入 {{ ready.length }} 个并检测
        </NButton>
      </div>
    </template>

    <template v-else>
      <NAlert v-if="skipped.length" type="warning" :show-icon="false" class="notice">
        {{ skipped.length }} 个没有导入：{{ skipped.map((s) => `${s.address}（${s.reason}）`).join('、') }}
      </NAlert>
      <div class="progress">
        <span>已导入 {{ created.length }} 个，检测 {{ done }} / {{ created.length }}</span>
        <NProgress type="line" :percentage="created.length ? Math.round((done / created.length) * 100) : 100" :show-indicator="false" />
      </div>
      <table class="table" data-testid="proxy-import-results">
        <thead>
          <tr>
            <th>名称</th>
            <th>出口</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in created" :key="p.id">
            <td class="mono">{{ p.name }}</td>
            <td>
              <span v-if="!checked[p.id]" class="tp-muted small">检测中…</span>
              <template v-else-if="checked[p.id]!.check.error">
                <NTag type="error" size="small">不可用</NTag> <span class="tp-muted small">{{ checked[p.id]!.check.error }}</span>
              </template>
              <span v-else>
                {{ checked[p.id]!.check.ip }}
                <span class="tp-muted small">{{ checked[p.id]!.check.location }} · {{ checked[p.id]!.check.latency_ms }} ms</span>
              </span>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="actions">
        <NButton
          v-if="!checking && failed.length"
          type="error"
          secondary
          :loading="removing"
          data-testid="proxy-import-drop-failed"
          @click="removeFailed"
        >
          删除不可用的 {{ failed.length }} 个
        </NButton>
        <NButton type="primary" :disabled="checking" @click="emit('update:show', false)">完成</NButton>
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

code,
.mono {
  font-family: ui-monospace, monospace;
}

.options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 10px 0;
  font-size: 13px;
}

.table {
  width: 100%;
  margin: 8px 0;
  border-collapse: collapse;
  font-size: 13px;
}

.table th {
  padding: 4px 8px;
  border-bottom: 1px solid var(--tp-border);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
}

.table td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  word-break: break-all;
}

.table tr.skip td {
  opacity: 0.7;
}

.small {
  font-size: 12px;
}

.notice {
  margin-bottom: 10px;
  font-size: 13px;
}

.progress {
  display: grid;
  gap: 4px;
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
