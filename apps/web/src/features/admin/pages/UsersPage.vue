<script setup lang="ts">
import { IconPlus, IconSearch } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  NButton,
  NCard,
  NDropdown,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPagination,
  NPopconfirm,
  NRadioButton,
  NRadioGroup,
  NResult,
  NSelect,
  NTag,
  useDialog,
  useMessage,
  type DropdownOption,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { PROVIDER_ICONS, PROVIDER_NAMES } from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { PLATFORM_ROLE_LABELS, platformAtLeast, ROLE_LABELS, type PlatformRole, type Role } from '@/app/navigation'
import { ApiError } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'

import {
  approveUser,
  createUser,
  createUserWorkspace,
  rejectUser,
  resetUserMfa,
  setUserPassword,
  updateUser,
  useUsers,
  USERS_PER_PAGE,
  type AdminUser,
  type UserStatus,
  type UserUpdate,
} from '../api'

/**
 * Platform users: everyone with an account on this installation. Platform admins approve sign-ups,
 * disable accounts, reset passwords and give users more workspaces; super admins also appoint
 * admins. None of this opens a workspace's content: that stays with its members.
 */
const session = useSession()
const message = useMessage()
const dialog = useDialog()
const router = useRouter()
const queryClient = useQueryClient()
const myRole = computed(() => session.user?.platform_role)
const isAdmin = computed(() => platformAtLeast(myRole.value, 'admin'))
const isSuperadmin = computed(() => myRole.value === 'superadmin')

const search = ref('')
const status = ref<UserStatus | 'all'>('all')
const page = ref(1)
watch([search, status], () => (page.value = 1))
const users = useUsers(() => ({
  q: search.value,
  status: status.value === 'all' ? undefined : status.value,
  page: page.value,
}))
const pending = computed(() => users.data.value?.pending ?? 0)

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

async function reload() {
  await queryClient.invalidateQueries({ queryKey: ['admin-users'] })
}

/** Admins manage plain users; super admins manage everyone but themselves. */
function manageable(user: AdminUser) {
  if (user.id === session.user?.id) return false
  return isSuperadmin.value || user.platform_role === 'user'
}

const busy = ref<string | null>(null)

async function run(user: AdminUser, action: () => Promise<unknown>, done: string, fallback = '操作失败') {
  busy.value = user.id
  try {
    await action()
    await reload()
    message.success(done)
  } catch (error) {
    fail(error, fallback)
  } finally {
    busy.value = null
  }
}

const change = (user: AdminUser, body: UserUpdate, done: string) => run(user, () => updateUser(user.id, body), done)

// ---------------------------------------------------------------- platform role

const ROLE_HINTS: Record<PlatformRole, string> = {
  superadmin: '可以管理所有用户、注册方式、默认功能，并任命管理员。',
  admin: '可以审核注册、管理普通用户、注册链接和各工作区开通的功能。',
  user: '只使用自己所在的工作区。',
}

function roleOptions(user: AdminUser): DropdownOption[] {
  return (['user', 'admin', 'superadmin'] as const)
    .filter((role) => role !== user.platform_role)
    .map((role) => ({ key: role, label: `设为${PLATFORM_ROLE_LABELS[role]}` }))
}

function setRole(user: AdminUser, role: PlatformRole) {
  dialog.warning({
    title: `把 ${user.display_name} 设为${PLATFORM_ROLE_LABELS[role]}？`,
    content: ROLE_HINTS[role] + '平台角色不会让对方看到别人工作区里的内容。',
    positiveText: '确定',
    negativeText: '取消',
    onPositiveClick: () =>
      change(user, { platform_role: role }, `${user.display_name} 现在是${PLATFORM_ROLE_LABELS[role]}`),
  })
}

// ---------------------------------------------------------------- new user

const creating = ref(false)
const newUser = reactive({ email: '', display_name: '', password: '', platform_role: 'user' as PlatformRole })
const saving = ref(false)

function openCreate() {
  Object.assign(newUser, { email: '', display_name: '', password: '', platform_role: 'user' })
  creating.value = true
}

async function saveNewUser() {
  saving.value = true
  try {
    const made = await createUser({ ...newUser, email: newUser.email.trim(), display_name: newUser.display_name.trim() })
    creating.value = false
    await reload()
    message.success(`已创建 ${made.display_name}（${made.email}），并为其建好了自己的工作区`)
  } catch (error) {
    fail(error, '创建失败')
  } finally {
    saving.value = false
  }
}

// ---------------------------------------------------------------- two-step sign-in

function confirmResetMfa(user: AdminUser) {
  dialog.warning({
    title: `重置 ${user.display_name} 的两步验证？`,
    content: '对方丢失了验证器和恢复码时使用。重置后对方会退出所有设备，用密码登录后可以重新开启。',
    positiveText: '重置',
    negativeText: '取消',
    onPositiveClick: () => resetMfa(user),
  })
}

async function resetMfa(user: AdminUser) {
  busy.value = user.id
  try {
    await resetUserMfa(user.id)
    await reload()
    message.success(`已重置 ${user.display_name} 的两步验证，对方需要重新登录，之后可以重新开启`)
  } catch (error) {
    fail(error, '重置失败')
  } finally {
    busy.value = null
  }
}

// ---------------------------------------------------------------- password

const resetting = ref<AdminUser | null>(null)
const newPassword = ref('')

async function savePassword() {
  const user = resetting.value
  if (!user) return
  saving.value = true
  try {
    await setUserPassword(user.id, newPassword.value)
    resetting.value = null
    newPassword.value = ''
    message.success(`已重置 ${user.display_name} 的密码，对方需要用新密码重新登录`)
  } catch (error) {
    fail(error, '重置失败')
  } finally {
    saving.value = false
  }
}

// ---------------------------------------------------------------- another workspace

const spaceFor = ref<AdminUser | null>(null)
const spaceName = ref('')

function openSpace(user: AdminUser) {
  spaceFor.value = user
  spaceName.value = `${user.display_name} 的团队`
}

async function saveSpace() {
  const user = spaceFor.value
  if (!user) return
  saving.value = true
  try {
    const made = await createUserWorkspace(user.id, spaceName.value.trim())
    spaceFor.value = null
    await reload()
    await queryClient.invalidateQueries({ queryKey: ['admin-workspaces'] })
    message.success(`已为 ${user.display_name} 新建工作区「${made.name}」，由对方邀请成员`)
  } catch (error) {
    fail(error, '新建失败')
  } finally {
    saving.value = false
  }
}

function openWorkspaces(user: AdminUser) {
  void router.push({
    name: 'settings-workspaces',
    params: router.currentRoute.value.params,
    query: { user: user.id, name: user.display_name },
  })
}

const moreOptions = (user: AdminUser): DropdownOption[] => [
  { key: 'password', label: '重置密码' },
  { key: 'workspace', label: '为其新建工作区' },
  // A platform admin may reset an ordinary user's password; resetting two-step sign-in as well would
  // let one role take over an account, so that stays with super admins.
  ...(isSuperadmin.value && user.mfa_enabled ? [{ key: 'mfa', label: '重置两步验证' }] : []),
  ...(isSuperadmin.value ? [{ type: 'divider', key: 'd' }, ...roleOptions(user)] : []),
]

function more(user: AdminUser, key: string) {
  if (key === 'password') resetting.value = user
  else if (key === 'workspace') openSpace(user)
  else if (key === 'mfa') confirmResetMfa(user)
  else setRole(user, key as PlatformRole)
}
</script>

<template>
  <NResult v-if="!isAdmin" status="403" title="需要平台管理员权限" description="只有平台管理员可以管理用户。" />
  <NCard v-else title="平台用户" size="small">
    <template #header-extra>
      <NButton type="primary" size="small" @click="openCreate">
        <template #icon><IconPlus :size="16" /></template>
        新建用户
      </NButton>
    </template>
    <div class="filters">
      <NRadioGroup v-model:value="status" size="small" aria-label="按状态筛选">
        <NRadioButton value="all">全部</NRadioButton>
        <NRadioButton value="pending">待审核{{ pending ? ` ${pending}` : '' }}</NRadioButton>
        <NRadioButton value="active">正常</NRadioButton>
        <NRadioButton value="disabled">已停用</NRadioButton>
      </NRadioGroup>
      <NInput v-model:value="search" clearable placeholder="按名称或邮箱搜索" class="search" :input-props="{ 'aria-label': '搜索用户' }">
        <template #prefix><IconSearch :size="16" /></template>
      </NInput>
    </div>
    <NEmpty
      v-if="users.isSuccess.value && !users.data.value?.items.length"
      :description="status === 'pending' ? '没有等待审核的注册' : '没有找到用户'"
    />
    <ul class="users">
      <li v-for="user in users.data.value?.items ?? []" :key="user.id" class="user" data-testid="user-row">
        <div class="info">
          <div class="line">
            <strong>{{ user.display_name }}</strong>
            <span class="tp-muted">{{ user.email }}</span>
            <NTag v-if="user.id === session.user?.id" size="small" :bordered="false">你</NTag>
            <NTag v-if="user.platform_role !== 'user'" size="small" type="primary" :bordered="false">
              {{ PLATFORM_ROLE_LABELS[user.platform_role] }}
            </NTag>
            <NTag v-if="user.status === 'pending'" size="small" type="warning" :bordered="false">待审核</NTag>
            <NTag v-if="user.status === 'disabled'" size="small" type="error" :bordered="false">已停用</NTag>
            <NTag v-if="user.mfa_enabled" size="small" type="success" :bordered="false">两步验证</NTag>
            <component
              :is="PROVIDER_ICONS[provider]"
              v-for="provider in user.providers"
              :key="provider"
              :size="16"
              stroke="1.6"
              class="tp-muted"
              :aria-label="`已绑定 ${PROVIDER_NAMES[provider]}`"
            />
          </div>
          <div class="small tp-muted">
            注册于 {{ formatDateTime(user.created_at) }}<template v-if="user.signup_link_id">（通过注册链接）</template> ·
            {{ user.last_login_at ? `上次登录 ${formatTime(user.last_login_at)}` : '从未登录' }}
          </div>
          <div v-if="user.workspaces.length" class="spaces">
            <button
              v-for="space in user.workspaces"
              :key="space.id"
              type="button"
              class="space"
              :title="`在工作区与功能中查看「${space.name}」`"
              @click="openWorkspaces(user)"
            >
              {{ space.name }} · {{ ROLE_LABELS[space.role as Role] ?? space.role }}
            </button>
          </div>
        </div>
        <div v-if="manageable(user)" class="ops">
          <template v-if="user.status === 'pending'">
            <NButton
              size="small"
              type="primary"
              :loading="busy === user.id"
              @click="run(user, () => approveUser(user.id), `已通过 ${user.display_name} 的注册，并为其建好了工作区`)"
            >
              通过
            </NButton>
            <NPopconfirm @positive-click="run(user, () => rejectUser(user.id), `已拒绝 ${user.display_name} 的注册`)">
              <template #trigger><NButton size="small" secondary>拒绝</NButton></template>
              拒绝后这个注册会被删除，对方可以重新注册。
            </NPopconfirm>
          </template>
          <template v-else>
            <NPopconfirm
              v-if="user.status === 'active'"
              @positive-click="change(user, { status: 'disabled' }, `已停用 ${user.display_name}`)"
            >
              <template #trigger><NButton size="small" secondary :loading="busy === user.id">停用</NButton></template>
              停用后 {{ user.display_name }} 会立即退出登录，也不能再登录。工作区和作品保留。
            </NPopconfirm>
            <NButton
              v-else
              size="small"
              secondary
              :loading="busy === user.id"
              @click="change(user, { status: 'active' }, `已启用 ${user.display_name}`)"
            >
              启用
            </NButton>
            <NDropdown trigger="click" :options="moreOptions(user)" @select="(key: string) => more(user, key)">
              <NButton size="small" quaternary>更多</NButton>
            </NDropdown>
          </template>
        </div>
      </li>
    </ul>
    <NPagination
      v-if="(users.data.value?.total ?? 0) > USERS_PER_PAGE"
      v-model:page="page"
      :page-size="USERS_PER_PAGE"
      :item-count="users.data.value?.total ?? 0"
      class="pages"
    />
  </NCard>

  <NModal
    :show="creating"
    preset="card"
    title="新建用户"
    style="width: min(520px, 94vw)"
    @update:show="(show: boolean) => (creating = show)"
  >
    <NForm label-placement="top">
      <NFormItem label="邮箱">
        <NInput v-model:value="newUser.email" :input-props="{ 'aria-label': '邮箱' }" placeholder="name@example.com" />
      </NFormItem>
      <NFormItem label="名称">
        <NInput v-model:value="newUser.display_name" :input-props="{ 'aria-label': '名称' }" maxlength="80" />
      </NFormItem>
      <NFormItem label="初始密码" feedback="至少 10 个字符。请通过安全的方式告诉对方。">
        <NInput
          v-model:value="newUser.password"
          type="password"
          show-password-on="click"
          :input-props="{ 'aria-label': '初始密码', autocomplete: 'new-password' }"
        />
      </NFormItem>
      <NFormItem v-if="isSuperadmin" label="平台角色" :feedback="ROLE_HINTS[newUser.platform_role]">
        <NSelect
          v-model:value="newUser.platform_role"
          :options="(['user', 'admin', 'superadmin'] as const).map((r) => ({ value: r, label: PLATFORM_ROLE_LABELS[r] }))"
          aria-label="平台角色"
        />
      </NFormItem>
    </NForm>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="creating = false">取消</NButton>
        <NButton
          type="primary"
          :loading="saving"
          :disabled="!newUser.email.trim() || !newUser.display_name.trim() || newUser.password.length < 10"
          @click="saveNewUser"
        >
          创建
        </NButton>
      </div>
    </template>
  </NModal>

  <NModal
    :show="resetting !== null"
    preset="card"
    :title="`重置 ${resetting?.display_name ?? ''} 的密码`"
    style="width: min(480px, 94vw)"
    @update:show="(show: boolean) => !show && ((resetting = null), (newPassword = ''))"
  >
    <p class="tp-muted small">对方会立即退出登录，之后用新密码登录。</p>
    <NInput
      v-model:value="newPassword"
      type="password"
      show-password-on="click"
      placeholder="新密码，至少 10 个字符"
      :input-props="{ 'aria-label': '新密码', autocomplete: 'new-password' }"
    />
    <template #footer>
      <div class="footer">
        <NButton secondary @click="resetting = null">取消</NButton>
        <NButton type="primary" :loading="saving" :disabled="newPassword.length < 10" @click="savePassword">重置</NButton>
      </div>
    </template>
  </NModal>

  <NModal
    :show="spaceFor !== null"
    preset="card"
    :title="`为 ${spaceFor?.display_name ?? ''} 新建工作区`"
    style="width: min(480px, 94vw)"
    @update:show="(show: boolean) => !show && (spaceFor = null)"
  >
    <p class="tp-muted small">
      对方是新工作区的所有者，由对方邀请成员。工作区按「工作区与功能」里的默认设置开通功能，之后可以单独调整。
    </p>
    <NInput v-model:value="spaceName" maxlength="80" :input-props="{ 'aria-label': '工作区名称' }" />
    <template #footer>
      <div class="footer">
        <NButton secondary @click="spaceFor = null">取消</NButton>
        <NButton type="primary" :loading="saving" :disabled="!spaceName.trim()" @click="saveSpace">新建</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 8px;
}

.search {
  max-width: 320px;
}

.users {
  margin: 0;
  padding: 0;
  list-style: none;
}

.user {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--tp-border);
}

.user:first-child {
  border-top: 0;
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

.spaces {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

.space {
  padding: 1px 8px;
  border: 1px solid var(--tp-border);
  border-radius: 999px;
  background: none;
  color: inherit;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.space:hover {
  border-color: var(--tp-secondary);
}

.ops {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pages {
  justify-content: flex-end;
  margin-top: 12px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
