<script setup lang="ts">
import { IconX } from '@tabler/icons-vue'
import { NButton, NModal, NRadioButton, NRadioGroup, NSelect, useDialog, useMessage, type SelectOption } from 'naive-ui'
import { computed, h, ref } from 'vue'

import { useMembers } from '@/features/members/api'
import { errorText } from '@/shared/api/client'

import { batchAccounts, useProxies, useRunners, type Account, type BatchChange, type BatchResult } from '../api'

/** Shown while accounts are selected in the list: one change to all of them. Checking logins, pausing
 * and resuming are for operators (on accounts granted to them); everything else is for admins. */
const props = defineProps<{ workspaceId: string; selected: Account[]; allTags: string[]; isAdmin: boolean }>()
const emit = defineEmits<{ done: []; clear: []; export: [] }>()
const message = useMessage()
const dialog = useDialog()

type Mode = 'tags' | 'owner' | 'proxy' | 'runner' | 'grants'
const TITLES: Record<Mode, string> = { tags: '标签', owner: '负责人', proxy: '代理', runner: '执行节点', grants: '授权成员' }
const mode = ref<Mode | null>(null)
const busy = ref(false)

const members = useMembers(() => props.workspaceId)
const proxies = useProxies(() => props.workspaceId, () => props.isAdmin)
const runners = useRunners(() => props.workspaceId, () => props.isAdmin)

const tagAction = ref<'add_tags' | 'remove_tags'>('add_tags')
const tags = ref<string[]>([])
const owner = ref<string | null>(null)
const proxy = ref<string | null>(null)
const runner = ref<string | null>(null)
const grantAction = ref<'grant' | 'revoke'>('grant')
const grantees = ref<string[]>([])

const tagOptions = computed<SelectOption[]>(() => props.allTags.map((t) => ({ label: t, value: t })))
const ownerOptions = computed<SelectOption[]>(() => [
  { label: '不设负责人', value: 'none' },
  ...(members.data.value ?? []).map((m) => ({ label: `${m.display_name}（${m.email}）`, value: m.user_id })),
])
const proxyOptions = computed<SelectOption[]>(() => [
  { label: '直连（不用代理）', value: 'direct' },
  ...(proxies.data.value ?? []).map((p) => ({
    label: `${p.name} · ${p.check.error ? '不可用' : p.check.ip ? `${p.check.ip}${p.check.location ? ` ${p.check.location}` : ''}` : '未检测'}`,
    value: p.id,
  })),
])
const runnerOptions = computed<SelectOption[]>(() =>
  (runners.data.value ?? []).map((r) => ({ label: `${r.name}${r.online ? '' : '（离线）'}`, value: r.id })),
)
const operatorOptions = computed<SelectOption[]>(() =>
  (members.data.value ?? []).filter((m) => m.role === 'operator').map((m) => ({ label: `${m.display_name}（${m.email}）`, value: m.user_id })),
)

const change = computed<BatchChange | null>(() => {
  switch (mode.value) {
    case 'tags':
      return tags.value.length ? { action: tagAction.value, tags: tags.value } : null
    case 'owner':
      return owner.value ? { action: 'set_owner', owner_id: owner.value === 'none' ? null : owner.value } : null
    case 'proxy':
      return proxy.value ? { action: 'set_proxy', proxy_id: proxy.value === 'direct' ? null : proxy.value } : null
    case 'runner':
      return runner.value ? { action: 'set_runner', runner_id: runner.value } : null
    case 'grants':
      return grantees.value.length ? { action: grantAction.value, user_ids: grantees.value } : null
    default:
      return null
  }
})

function openMode(next: Mode) {
  tags.value = []
  owner.value = proxy.value = runner.value = null
  grantees.value = []
  mode.value = next
}

/** Apply `body` to the selection and say what happened, naming every account that was left alone. */
async function apply(body: BatchChange, verb: string) {
  busy.value = true
  let result: BatchResult
  try {
    result = await batchAccounts(
      props.workspaceId,
      props.selected.map((a) => a.id),
      body,
    )
  } catch (error) {
    message.error(errorText(error, '操作失败，请稍后重试'))
    return
  } finally {
    busy.value = false
  }
  mode.value = null
  emit('done')
  if (!result.skipped.length) {
    message.success(`已${verb} ${result.done.length} 个账号`)
    return
  }
  dialog.warning({
    title: `${result.done.length} 个已${verb}，${result.skipped.length} 个没有改动`,
    content: () =>
      h(
        'ul',
        { class: 'batch-skipped', 'data-testid': 'batch-skipped' },
        result.skipped.map((s) => h('li', [h('strong', s.name || '未知账号'), `：${s.reason}`])),
      ),
    positiveText: '知道了',
  })
}

function check() {
  void apply({ action: 'check_login' }, '开始检查')
}

function pause() {
  void apply({ action: 'pause', reason: '' }, '暂停')
}

function resume() {
  void apply({ action: 'resume' }, '恢复')
}

function remove() {
  dialog.warning({
    title: `删除选中的 ${props.selected.length} 个账号？`,
    content: '它们排队和定时的发布会取消，执行节点上的浏览器资料（登录状态）也会删除，发布记录会保留。正在使用或有发布等待核对的账号不会删除。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => apply({ action: 'delete' }, '删除'),
  })
}

function confirm() {
  if (change.value) void apply(change.value, '修改')
}
</script>

<template>
  <div class="bar" role="toolbar" aria-label="批量操作" data-testid="batch-bar">
    <strong>已选 {{ selected.length }} 个</strong>
    <NButton size="small" secondary :loading="busy" data-testid="batch-check" @click="check">检查登录</NButton>
    <NButton size="small" secondary :loading="busy" @click="pause">暂停发布</NButton>
    <NButton size="small" secondary :loading="busy" @click="resume">恢复发布</NButton>
    <NButton size="small" secondary data-testid="batch-export" @click="emit('export')">导出</NButton>
    <template v-if="isAdmin">
      <span class="sep" />
      <NButton size="small" secondary @click="openMode('tags')">标签</NButton>
      <NButton size="small" secondary @click="openMode('owner')">负责人</NButton>
      <NButton size="small" secondary @click="openMode('proxy')">代理</NButton>
      <NButton size="small" secondary @click="openMode('runner')">执行节点</NButton>
      <NButton size="small" secondary @click="openMode('grants')">授权</NButton>
      <NButton size="small" secondary type="error" :loading="busy" @click="remove">删除</NButton>
    </template>
    <NButton size="small" quaternary class="clear" @click="emit('clear')">
      <template #icon><IconX :size="14" /></template>
      取消选择
    </NButton>
  </div>

  <NModal
    :show="!!mode"
    preset="card"
    :title="mode ? `设置 ${selected.length} 个账号的${TITLES[mode]}` : ''"
    style="width: min(460px, 94vw)"
    @update:show="!$event && (mode = null)"
  >
    <div class="form" data-testid="batch-dialog">
      <template v-if="mode === 'tags'">
        <NRadioGroup v-model:value="tagAction" size="small">
          <NRadioButton value="add_tags">加上</NRadioButton>
          <NRadioButton value="remove_tags">去掉</NRadioButton>
        </NRadioGroup>
        <NSelect v-model:value="tags" multiple filterable tag :options="tagOptions" placeholder="选择或输入标签，回车添加" />
      </template>
      <NSelect v-else-if="mode === 'owner'" v-model:value="owner" filterable :options="ownerOptions" placeholder="选择成员" />
      <template v-else-if="mode === 'proxy'">
        <NSelect v-model:value="proxy" filterable :options="proxyOptions" placeholder="选择代理" />
        <p class="tp-muted hint">正在使用的账号会跳过。换代理后，下次打开浏览器时会重新检测出口。</p>
      </template>
      <template v-else-if="mode === 'runner'">
        <NSelect v-model:value="runner" filterable :options="runnerOptions" placeholder="选择执行节点" />
        <p class="tp-muted hint">浏览器资料留在原来的电脑上，换节点后这些账号要重新登录。</p>
      </template>
      <template v-else-if="mode === 'grants'">
        <NRadioGroup v-model:value="grantAction" size="small">
          <NRadioButton value="grant">授权给</NRadioButton>
          <NRadioButton value="revoke">取消授权</NRadioButton>
        </NRadioGroup>
        <NSelect v-model:value="grantees" multiple filterable :options="operatorOptions" placeholder="选择运营成员" />
        <p class="tp-muted hint">管理员和所有者始终可以使用全部账号；编辑和只读成员不能使用账号。</p>
      </template>
      <div class="actions">
        <NButton @click="mode = null">取消</NButton>
        <NButton type="primary" :disabled="!change" :loading="busy" @click="confirm">应用到 {{ selected.length }} 个账号</NButton>
      </div>
    </div>
  </NModal>
</template>

<style scoped>
.bar {
  position: sticky;
  bottom: calc(var(--tp-sticky-bottom, 0px) + 12px);
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding: 10px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
}

.sep {
  width: 1px;
  height: 20px;
  background: var(--tp-border);
}

.clear {
  margin-left: auto;
}

.form {
  display: grid;
  gap: 12px;
}

.hint {
  margin: 0;
  font-size: 12px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

:global(.batch-skipped) {
  margin: 0;
  padding-left: 18px;
  max-height: 240px;
  overflow: auto;
}
</style>
