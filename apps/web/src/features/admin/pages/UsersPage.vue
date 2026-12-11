<script setup lang="ts">
import { IconPlus, IconSearch } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  NButton,
  NCard,
  NCheckbox,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPagination,
  NPopconfirm,
  NResult,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { PROVIDER_ICONS, PROVIDER_NAMES } from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { ApiError } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'

import {
  createUser,
  resetUserMfa,
  setUserPassword,
  updateUser,
  useUsers,
  USERS_PER_PAGE,
  type UserSummary,
  type UserUpdate,
} from '../api'

const session = useSession()
const message = useMessage()
const queryClient = useQueryClient()
const isSuperadmin = computed(() => session.user?.is_superadmin ?? false)

const search = ref('')
const page = ref(1)
watch(search, () => (page.value = 1))
const users = useUsers(() => ({ q: search.value, page: page.value }))

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

async function reload() {
  await queryClient.invalidateQueries({ queryKey: ['admin-users'] })
}

const busy = ref<string | null>(null)

async function change(user: UserSummary, body: UserUpdate, done: string) {
  busy.value = user.id
  try {
    await updateUser(user.id, body)
    await reload()
    message.success(done)
  } catch (error) {
    fail(error, '操作失败')
  } finally {
    busy.value = null
  }
}

// ---------------------------------------------------------------- new user

const creating = ref(false)
const newUser = reactive({ email: '', display_name: '', password: '', is_superadmin: false })
const saving = ref(false)

function openCreate() {
  Object.assign(newUser, { email: '', display_name: '', password: '', is_superadmin: false })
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

async function resetMfa(user: UserSummary) {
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

const resetting = ref<UserSummary | null>(null)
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
</script>

<template>
  <NResult v-if="!isSuperadmin" status="403" title="需要超级管理员权限" description="只有超级管理员可以管理用户。" />
  <NCard v-else title="全部用户" size="small">
    <template #header-extra>
      <NButton type="primary" size="small" @click="openCreate">
        <template #icon><IconPlus :size="16" /></template>
        新建用户
      </NButton>
    </template>
    <NInput v-model:value="search" clearable placeholder="按名称或邮箱搜索" class="search" :input-props="{ 'aria-label': '搜索用户' }">
      <template #prefix><IconSearch :size="16" /></template>
    </NInput>
    <NEmpty v-if="users.isSuccess.value && !users.data.value?.items.length" description="没有找到用户" />
    <ul class="users">
      <li v-for="user in users.data.value?.items ?? []" :key="user.id" class="user" data-testid="user-row">
        <div class="info">
          <div class="line">
            <strong>{{ user.display_name }}</strong>
            <span class="tp-muted">{{ user.email }}</span>
            <NTag v-if="user.id === session.user?.id" size="small" :bordered="false">你</NTag>
            <NTag v-if="user.is_superadmin" size="small" type="primary" :bordered="false">超级管理员</NTag>
            <NTag v-if="!user.is_active" size="small" type="error" :bordered="false">已停用</NTag>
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
            注册于 {{ formatDateTime(user.created_at) }} · {{ user.last_login_at ? `上次登录 ${formatTime(user.last_login_at)}` : '从未登录' }}
          </div>
        </div>
        <div v-if="user.id !== session.user?.id" class="ops">
          <NPopconfirm
            v-if="user.is_active"
            @positive-click="change(user, { is_active: false }, `已停用 ${user.display_name}`)"
          >
            <template #trigger><NButton size="small" secondary :loading="busy === user.id">停用</NButton></template>
            停用后 {{ user.display_name }} 会立即退出登录，也不能再登录。工作区和作品保留。
          </NPopconfirm>
          <NButton v-else size="small" secondary :loading="busy === user.id" @click="change(user, { is_active: true }, `已启用 ${user.display_name}`)">
            启用
          </NButton>
          <NPopconfirm
            @positive-click="
              change(
                user,
                { is_superadmin: !user.is_superadmin },
                user.is_superadmin ? `已取消 ${user.display_name} 的超级管理员` : `已将 ${user.display_name} 设为超级管理员`,
              )
            "
          >
            <template #trigger>
              <NButton size="small" quaternary>{{ user.is_superadmin ? '取消超级管理员' : '设为超级管理员' }}</NButton>
            </template>
            {{ user.is_superadmin ? `${user.display_name} 将不能再管理用户和注册设置。` : `${user.display_name} 将可以管理所有用户和注册设置。` }}
          </NPopconfirm>
          <NButton size="small" quaternary @click="resetting = user">重置密码</NButton>
          <NPopconfirm v-if="user.mfa_enabled" @positive-click="resetMfa(user)">
            <template #trigger><NButton size="small" quaternary :loading="busy === user.id">重置两步验证</NButton></template>
            {{ user.display_name }} 丢失了验证器和恢复码时使用。重置后对方会退出所有设备，用密码登录后可以重新开启。
          </NPopconfirm>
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
      <NCheckbox v-model:checked="newUser.is_superadmin">设为超级管理员</NCheckbox>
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
</template>

<style scoped>
.search {
  max-width: 360px;
  margin-bottom: 8px;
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
