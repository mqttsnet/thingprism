<script setup lang="ts">
import { IconPlus } from '@tabler/icons-vue'
import { NAlert, NButton, NCard, NEmpty, NRadioButton, NRadioGroup, NSpin, useDialog, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { platformById, usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  confirmExit,
  deleteAccount,
  pauseAccount,
  resumeAccount,
  startSession,
  updateAccount,
  useAccounts,
  useRefreshAccounts,
  useRunners,
  type Account,
  type BrowserSession,
} from '../api'
import AccountCard from '../components/AccountCard.vue'
import AccountDialog from '../components/AccountDialog.vue'
import BrowserViewer from '../components/BrowserViewer.vue'
import EnvironmentDialog from '../components/EnvironmentDialog.vue'
import GrantsDialog from '../components/GrantsDialog.vue'

/** Platform accounts: log in, see whether each can publish now, and fix what stops it. */
const { workspaceId, workspace, can, isAdmin } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshAccounts()

const platform = ref('')
const platforms = usePlatforms(workspaceId)
const accounts = useAccounts(workspaceId, computed(() => ({ platform: platform.value || null })))
const runners = useRunners(workspaceId, () => can('operator'))
const canOperate = computed(() => can('operator'))
const items = computed(() => accounts.data.value ?? [])
const offline = computed(() => runners.isSuccess.value && !(runners.data.value ?? []).some((r) => r.online))

const route = useRoute()
const router = useRouter()
const adding = ref(false)
// 新建 → 平台账号 and the setup step link here with ?add=1.
watch(
  () => route.query.add,
  (add) => {
    if (add !== '1') return
    if (isAdmin.value) adding.value = true
    void router.replace({ query: { ...route.query, add: undefined } })
  },
  { immediate: true },
)
const editing = ref<Account | null>(null)
const environment = ref<Account | null>(null)
const granting = ref<Account | null>(null)
const viewer = ref<{ sessionId: string; account: Account } | null>(null)

function platformOf(a: Account) {
  return platformById(platforms.data.value, a.platform)
}

async function run(task: () => Promise<unknown>, done?: string) {
  try {
    await task()
    if (done) message.success(done)
  } catch (error) {
    message.error(errorText(error, '操作失败，请稍后重试'))
  } finally {
    await refresh()
  }
}

async function open(account: Account, kind: 'login' | 'takeover') {
  try {
    const session = await startSession(workspaceId.value, account.id, kind)
    viewer.value = { sessionId: session.id, account }
  } catch (error) {
    message.error(errorText(error, '浏览器没有打开'))
  }
  await refresh()
}

async function viewerClosed(session: BrowserSession | null) {
  const account = viewer.value?.account
  viewer.value = null
  await refresh()
  if (session?.logged_in && account) message.success(`「${account.name}」已登录，可以发布了`)
}

/** A new account: log in right away when its browser can start. */
async function added(account: Account) {
  await refresh()
  if (account.environment.runner_online && account.can_use) await open(account, 'login')
  else message.info(`已添加「${account.name}」。执行节点在线后点「登录」。`)
}

function pause(account: Account) {
  void run(() => pauseAccount(workspaceId.value, account.id), `已暂停「${account.name}」的发布队列`)
}

function remove(account: Account) {
  dialog.warning({
    title: `删除「${account.name}」？`,
    content: '它排队和定时的发布会取消，执行节点上的浏览器资料（登录状态）也会删除。发布记录会保留。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => run(() => deleteAccount(workspaceId.value, account.id), '账号已删除'),
  })
}

function toggleDisabled(account: Account) {
  const disabled = account.status !== 'disabled'
  void run(() => updateAccount(workspaceId.value, account.id, { disabled }), disabled ? '账号已停用' : '账号已启用')
}

function onEvent(account: Account, event: string) {
  switch (event) {
    case 'login':
    case 'takeover':
      return open(account, event)
    case 'pause':
      return pause(account)
    case 'resume':
      return run(() => resumeAccount(workspaceId.value, account.id), '已恢复，排队的发布会继续')
    case 'confirmExit':
      return run(() => confirmExit(workspaceId.value, account.id), '已记下新的出口')
    case 'edit':
      editing.value = account
      return
    case 'environment':
      environment.value = account
      return
    case 'grants':
      granting.value = account
      return
    case 'toggleDisabled':
      return toggleDisabled(account)
    case 'remove':
      return remove(account)
  }
}
</script>

<template>
  <PageHeader
    title="平台账号"
    :trail="[workspace?.name ?? '', '账号与环境']"
    description="每个账号有自己的浏览器：登录状态、代理和所在的执行节点都分开保存。同一个账号同一时间只做一件事。"
  >
    <template #actions>
      <NButton v-if="isAdmin" type="primary" data-testid="add-account" @click="adding = true">
        <template #icon><IconPlus :size="16" /></template>
        添加账号
      </NButton>
    </template>
  </PageHeader>

  <NAlert v-if="offline && canOperate" type="warning" class="notice" title="没有在线的执行节点">
    账号的浏览器运行在执行节点上，节点离线时不能登录和发布。「本机」节点随服务启动；其他节点要在那台电脑上运行起来。
    <RouterLink :to="{ name: 'runners', params: { workspaceId } }">查看执行节点</RouterLink>
  </NAlert>

  <NCard size="small" class="filters">
    <NRadioGroup v-model:value="platform" size="small" name="platform">
      <NRadioButton value="">全部平台</NRadioButton>
      <NRadioButton v-for="p in platforms.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</NRadioButton>
    </NRadioGroup>
  </NCard>

  <NSpin :show="accounts.isPending.value">
    <NEmpty v-if="accounts.isSuccess.value && !items.length" :description="platform ? '这个平台还没有账号' : '还没有平台账号'" class="empty">
      <template #extra>
        <ol class="steps tp-muted">
          <li>添加账号，选择平台和运行浏览器的执行节点</li>
          <li>点「登录」，在弹出的浏览器画面里扫码或输入验证码</li>
          <li>在平台稿里点「发布」，选择这个账号</li>
        </ol>
        <NButton v-if="isAdmin" secondary @click="adding = true">添加账号</NButton>
      </template>
    </NEmpty>
    <div v-else class="grid">
      <AccountCard
        v-for="a in items"
        :key="a.id"
        :account="a"
        :platform-name="platformOf(a)?.name ?? a.platform"
        :platform-short="platformOf(a)?.short ?? '?'"
        :is-admin="isAdmin"
        :can-operate="canOperate"
        @login="onEvent(a, 'login')"
        @takeover="onEvent(a, 'takeover')"
        @pause="onEvent(a, 'pause')"
        @resume="onEvent(a, 'resume')"
        @confirm-exit="onEvent(a, 'confirmExit')"
        @edit="onEvent(a, 'edit')"
        @environment="onEvent(a, 'environment')"
        @grants="onEvent(a, 'grants')"
        @toggle-disabled="onEvent(a, 'toggleDisabled')"
        @remove="onEvent(a, 'remove')"
      />
    </div>
  </NSpin>

  <AccountDialog :show="adding" :workspace-id="workspaceId" :is-admin="isAdmin" @update:show="adding = $event" @saved="added" />
  <AccountDialog
    :show="!!editing"
    :workspace-id="workspaceId"
    :account="editing"
    :is-admin="isAdmin"
    @update:show="!$event && (editing = null)"
    @saved="refresh()"
  />
  <EnvironmentDialog :workspace-id="workspaceId" :account="environment" @close="environment = null" @saved="(environment = null), refresh()" />
  <GrantsDialog :workspace-id="workspaceId" :account="granting" @close="granting = null" @saved="(granting = null), refresh()" />
  <BrowserViewer
    :workspace-id="workspaceId"
    :session-id="viewer?.sessionId ?? null"
    :account-name="viewer?.account.name ?? ''"
    @closed="viewerClosed"
  />
</template>

<style scoped>
.notice,
.filters {
  margin-bottom: 16px;
}

.empty {
  margin-top: 48px;
}

.steps {
  max-width: 420px;
  margin: 0 auto 12px;
  padding-left: 20px;
  text-align: left;
  font-size: 13px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
</style>
