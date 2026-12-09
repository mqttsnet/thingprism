<script setup lang="ts">
import { IconPlus } from '@tabler/icons-vue'
import {
  NButton,
  NCard,
  NDynamicTags,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NRadioButton,
  NRadioGroup,
  NSpin,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { checkProxy, createProxy, deleteProxy, updateProxy, useProxies, useRefreshAccounts, type Proxy, type ProxyIn } from '../api'

/** Proxies accounts can use. Passwords are stored sealed and never shown again. */
const { workspaceId, workspace } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshAccounts()
const proxies = useProxies(workspaceId)
const items = computed(() => proxies.data.value ?? [])

const editing = ref<Proxy | null>(null)
const open = ref(false)
const form = ref<ProxyIn>({ name: '', kind: 'http', host: '', port: 8080, username: null, password: null, tags: [] })
const saving = ref(false)
const checking = ref<string | null>(null)

function edit(proxy: Proxy | null) {
  editing.value = proxy
  form.value = proxy
    ? { name: proxy.name, kind: proxy.kind, host: proxy.host, port: proxy.port, username: proxy.username, password: null, tags: [...proxy.tags] }
    : { name: '', kind: 'http', host: '', port: 8080, username: null, password: null, tags: [] }
  open.value = true
}

async function save() {
  saving.value = true
  try {
    const body = { ...form.value, username: form.value.username?.trim() || null }
    const saved = editing.value ? await updateProxy(workspaceId.value, editing.value.id, body) : await createProxy(workspaceId.value, body)
    open.value = false
    await refresh()
    void check(saved)
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

async function check(proxy: Proxy) {
  checking.value = proxy.id
  try {
    const result = await checkProxy(workspaceId.value, proxy.id)
    if (result.check.error) message.warning(`「${proxy.name}」：${result.check.error}`)
    else message.success(`「${proxy.name}」可用，出口 ${result.check.ip}`)
  } catch (error) {
    message.error(errorText(error, '检测失败'))
  } finally {
    checking.value = null
    await refresh()
  }
}

function remove(proxy: Proxy) {
  dialog.warning({
    title: `删除代理「${proxy.name}」？`,
    content: proxy.accounts ? `还有 ${proxy.accounts} 个账号在用它，请先在账号的浏览器环境里换掉。` : '删除后不能恢复。',
    positiveText: '删除',
    negativeText: '取消',
    positiveButtonProps: { disabled: proxy.accounts > 0 },
    onPositiveClick: async () => {
      try {
        await deleteProxy(workspaceId.value, proxy.id)
        await refresh()
      } catch (error) {
        message.error(errorText(error, '删除失败'))
      }
    },
  })
}
</script>

<template>
  <PageHeader
    title="代理"
    :trail="[workspace?.name ?? '', '账号与环境']"
    description="账号的浏览器可以通过代理访问平台。检测从服务器所在的网络查出口地址；执行节点每次发布前也会再查一次，出口变了会提醒。"
  >
    <template #actions>
      <NButton type="primary" @click="edit(null)">
        <template #icon><IconPlus :size="16" /></template>
        添加代理
      </NButton>
    </template>
  </PageHeader>
  <NCard>
    <NSpin :show="proxies.isPending.value">
      <NEmpty v-if="proxies.isSuccess.value && !items.length" description="还没有代理。账号不设代理时直接从执行节点所在的网络访问平台。" />
      <table v-else class="table">
        <thead>
          <tr>
            <th>名称</th>
            <th>地址</th>
            <th>出口</th>
            <th>账号</th>
            <th />
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in items" :key="p.id" data-testid="proxy-row">
            <td>
              <strong>{{ p.name }}</strong>
              <div class="tags"><NTag v-for="t in p.tags" :key="t" size="tiny" :bordered="false">{{ t }}</NTag></div>
            </td>
            <td class="mono">
              {{ p.kind }}://{{ p.username ? `${p.username}:${p.password_hint ?? ''}@` : '' }}{{ p.host }}:{{ p.port }}
            </td>
            <td>
              <template v-if="p.check.error"><NTag type="error" size="small">不可用</NTag> <span class="tp-muted small">{{ p.check.error }}</span></template>
              <template v-else-if="p.check.ip">
                <span>{{ p.check.ip }}</span>
                <span class="tp-muted small"> {{ p.check.location }} · {{ p.check.latency_ms }} ms</span>
              </template>
              <span v-else class="tp-muted small">未检测</span>
              <div v-if="p.check.checked_at" class="tp-muted small">{{ formatTime(p.check.checked_at) }}</div>
            </td>
            <td>{{ p.accounts }}</td>
            <td class="ops">
              <NButton size="tiny" secondary :loading="checking === p.id" @click="check(p)">检测</NButton>
              <NButton size="tiny" quaternary @click="edit(p)">编辑</NButton>
              <NButton size="tiny" quaternary type="error" @click="remove(p)">删除</NButton>
            </td>
          </tr>
        </tbody>
      </table>
    </NSpin>
  </NCard>

  <NModal v-model:show="open" preset="card" :title="editing ? '编辑代理' : '添加代理'" style="width: min(540px, 94vw)">
    <NForm label-placement="top" @submit.prevent="save">
      <NFormItem label="名称" required>
        <NInput v-model:value="form.name" maxlength="80" placeholder="例如：上海家宽 1" />
      </NFormItem>
      <NFormItem label="类型">
        <NRadioGroup v-model:value="form.kind">
          <NRadioButton value="http">HTTP</NRadioButton>
          <NRadioButton value="https">HTTPS</NRadioButton>
          <NRadioButton value="socks5">SOCKS5</NRadioButton>
        </NRadioGroup>
      </NFormItem>
      <div class="row">
        <NFormItem label="主机" required class="grow">
          <NInput v-model:value="form.host" placeholder="proxy.example.com 或 IP" />
        </NFormItem>
        <NFormItem label="端口" required>
          <NInputNumber v-model:value="form.port" :min="1" :max="65535" :show-button="false" />
        </NFormItem>
      </div>
      <div class="row">
        <NFormItem label="用户名" class="grow">
          <NInput v-model:value="form.username" placeholder="不需要认证时留空" />
        </NFormItem>
        <NFormItem label="密码" class="grow">
          <NInput
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            :placeholder="editing?.password_hint ? `已保存，留空不变` : ''"
          />
        </NFormItem>
      </div>
      <p v-if="form.kind === 'socks5'" class="tp-muted small">浏览器不支持带用户名密码的 SOCKS5 代理，这类代理请换成 HTTP。</p>
      <NFormItem label="标签">
        <NDynamicTags v-model:value="form.tags" :max="20" />
      </NFormItem>
      <div class="actions">
        <NButton v-if="editing?.password_hint" quaternary @click="form.password = ''">清除密码</NButton>
        <NButton @click="open = false">取消</NButton>
        <NButton type="primary" attr-type="submit" :loading="saving" :disabled="!form.name.trim() || !form.host.trim()">保存并检测</NButton>
      </div>
    </NForm>
  </NModal>
</template>

<style scoped>
.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.table th {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
}

.table td {
  padding: 8px;
  border-bottom: 1px solid var(--tp-border);
  vertical-align: top;
}

.mono {
  font-family: ui-monospace, monospace;
  word-break: break-all;
}

.small {
  font-size: 12px;
}

.tags {
  display: flex;
  gap: 4px;
  margin-top: 2px;
}

.ops {
  white-space: nowrap;
  text-align: right;
}


.row {
  display: flex;
  gap: 12px;
}

.grow {
  flex: 1;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
