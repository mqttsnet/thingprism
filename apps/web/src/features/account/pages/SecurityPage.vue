<script setup lang="ts">
import { IconCopy, IconDeviceDesktop, IconDownload, IconKey, IconShieldCheck } from '@tabler/icons-vue'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NQrCode,
  NSpin,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { securityDetails, securitySource } from '@/app/auth/securityEvents'
import { useSession } from '@/app/auth/session'
import { api, ApiError, unwrap, type Schemas } from '@/shared/api/client'
import { saveFile } from '@/shared/lib/download'
import { formatDateTime, formatTime } from '@/shared/lib/format'
import { describeUserAgent } from '@/shared/lib/userAgent'
import { copyText } from '@/shared/lib/clipboard'

/** The signed-in user's own security: password, two-step sign-in, devices, and recent sign-in activity. */
const session = useSession()
const message = useMessage()
const queryClient = useQueryClient()

const mfa = useQuery({ queryKey: ['auth-mfa'], queryFn: () => unwrap(api.GET('/api/auth/mfa')) })
const devices = useQuery({ queryKey: ['auth-sessions'], queryFn: () => unwrap(api.GET('/api/auth/sessions')) })

const ACTIVITY_PAGE = 20
const activityPage = ref(0)
const activity = useQuery({
  queryKey: computed(() => ['auth-activity', activityPage.value]),
  queryFn: () =>
    unwrap(
      api.GET('/api/auth/activity', {
        params: { query: { limit: ACTIVITY_PAGE, offset: activityPage.value * ACTIVITY_PAGE } },
      }),
    ),
  placeholderData: keepPreviousData,
})
const activityPages = computed(() => Math.ceil((activity.data.value?.total ?? 0) / ACTIVITY_PAGE))

async function refresh() {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: ['auth-mfa'] }),
    queryClient.invalidateQueries({ queryKey: ['auth-sessions'] }),
    queryClient.invalidateQueries({ queryKey: ['auth-activity'] }),
  ])
}

function failure(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

// ---------------------------------------------------------------- password

const MIN_PASSWORD = 10
const changing = ref(false)
const passwordForm = ref({ current: '', next: '', repeat: '' })
const passwordError = ref('')
const passwordWorking = ref(false)

/** What is wrong with the new password before it is sent, or '' when it can go. */
const passwordProblem = computed(() => {
  const { next, repeat } = passwordForm.value
  if (next && next.length < MIN_PASSWORD) return `新密码至少 ${MIN_PASSWORD} 位`
  if (repeat && repeat !== next) return '两次输入的新密码不一样'
  return ''
})
// The server's answer is about what was sent; editing a field starts over.
watch(passwordForm, () => (passwordError.value = ''), { deep: true })
const passwordReady = computed(
  () => Boolean(passwordForm.value.current && passwordForm.value.next && passwordForm.value.repeat) && !passwordProblem.value,
)

function openPassword() {
  passwordForm.value = { current: '', next: '', repeat: '' }
  passwordError.value = ''
  changing.value = true
}

async function changePassword() {
  if (!passwordReady.value) return
  passwordWorking.value = true
  passwordError.value = ''
  try {
    await unwrap(
      api.POST('/api/auth/password', {
        body: { current_password: passwordForm.value.current, new_password: passwordForm.value.next },
      }),
    )
    changing.value = false
    await refresh()
    message.success('密码已修改，其他设备已退出登录')
  } catch (error) {
    passwordError.value = failure(error, '修改失败，请稍后重试')
  } finally {
    passwordWorking.value = false
  }
}

// ---------------------------------------------------------------- turning it on

type Stage = 'password' | 'scan' | 'codes'
const dialog = ref<'enable' | 'codes' | 'disable' | null>(null)
const stage = ref<Stage>('password')
const password = ref('')
const code = ref('')
const setup = ref<Schemas['TotpSetupOut'] | null>(null)
const codes = ref<string[]>([])
const working = ref(false)
const formError = ref('')

function open(which: 'enable' | 'codes' | 'disable') {
  password.value = ''
  code.value = ''
  setup.value = null
  codes.value = []
  formError.value = ''
  stage.value = 'password'
  dialog.value = which
}

async function close() {
  const changed = codes.value.length > 0
  dialog.value = null
  if (changed) {
    await session.load()
    await refresh()
  }
}

async function run(action: () => Promise<void>, fallback: string) {
  working.value = true
  formError.value = ''
  try {
    await action()
  } catch (error) {
    formError.value = failure(error, fallback)
  } finally {
    working.value = false
  }
}

const startEnable = () =>
  run(async () => {
    setup.value = await unwrap(api.POST('/api/auth/mfa/totp', { body: { password: password.value } }))
    stage.value = 'scan'
  }, '无法开始设置')

const confirmEnable = () =>
  run(async () => {
    const result = await unwrap(api.POST('/api/auth/mfa/totp/confirm', { body: { code: code.value.trim() } }))
    codes.value = result.codes
    stage.value = 'codes'
  }, '验证失败')

const resetCodes = () =>
  run(async () => {
    const result = await unwrap(api.POST('/api/auth/mfa/recovery-codes', { body: { password: password.value } }))
    codes.value = result.codes
    stage.value = 'codes'
  }, '生成失败')

const disable = () =>
  run(async () => {
    await unwrap(api.POST('/api/auth/mfa/disable', { body: { password: password.value, code: code.value.trim() } }))
    dialog.value = null
    await session.load()
    await refresh()
    message.success('已关闭两步验证')
  }, '关闭失败')

const codesText = computed(() =>
  [
    `ThingPrism 恢复码（${session.user?.email ?? ''}）`,
    '手机上的验证器不能用时，每个恢复码可以代替验证码登录一次。请放在安全的地方。',
    '',
    ...codes.value,
    '',
  ].join('\n'),
)

async function copyCodes() {
  if (await copyText(codesText.value)) message.success('已复制恢复码')
  else message.error('无法复制，请手动选中或下载')
}

function downloadCodes() {
  saveFile('thingprism-recovery-codes.txt', codesText.value, 'text/plain;charset=utf-8')
}

// ---------------------------------------------------------------- devices

const METHOD_LABELS: Record<string, string> = {
  password: '密码登录',
  google: 'Google 登录',
  github: 'GitHub 登录',
  setup: '首次初始化',
  register: '注册后登录',
  invitation: '通过邀请加入',
}
const busyDevice = ref<string | null>(null)

async function signOut(device: Schemas['SessionOut']) {
  busyDevice.value = device.id
  try {
    await unwrap(api.DELETE('/api/auth/sessions/{session_id}', { params: { path: { session_id: device.id } } }))
    await refresh()
    message.success(`已让 ${describeUserAgent(device.user_agent)} 退出登录`)
  } catch (error) {
    message.error(failure(error, '操作失败'))
  } finally {
    busyDevice.value = null
  }
}

async function signOutOthers() {
  busyDevice.value = 'others'
  try {
    await unwrap(api.POST('/api/auth/sessions/sign-out-others'))
    await refresh()
    message.success('其他设备都已退出登录')
  } catch (error) {
    message.error(failure(error, '操作失败'))
  } finally {
    busyDevice.value = null
  }
}

const others = computed(() => (devices.data.value ?? []).filter((d) => !d.current).length)
</script>

<template>
  <div class="sections">
    <NCard title="登录密码" size="small" data-testid="password-card">
      <div class="state">
        <IconKey :size="28" stroke="1.6" class="tp-muted" />
        <div>
          <strong>用邮箱和密码登录</strong>
          <div class="small tp-muted">定期更换、不和其他网站共用。修改后，除了这台设备，其他设备都会退出登录。</div>
        </div>
      </div>
      <div class="actions">
        <NButton size="small" secondary data-testid="change-password" @click="openPassword">修改密码</NButton>
      </div>
    </NCard>

    <NCard title="两步验证" size="small" data-testid="mfa-card">
      <NSpin :show="mfa.isLoading.value">
        <div v-if="mfa.data.value?.enabled" class="state">
          <IconShieldCheck :size="28" stroke="1.6" class="on" />
          <div>
            <div class="line">
              <strong>已开启</strong>
              <NTag size="small" type="success" :bordered="false">验证器</NTag>
            </div>
            <div class="small tp-muted">
              开启于 {{ formatDateTime(mfa.data.value.enabled_at ?? '') }} · 还剩 {{ mfa.data.value.recovery_codes_left }} 个恢复码
            </div>
          </div>
        </div>
        <div v-else class="state">
          <IconShieldCheck :size="28" stroke="1.6" class="tp-muted" />
          <div>
            <strong>未开启</strong>
            <div class="small tp-muted">
              开启后，登录时除了密码（或 Google、GitHub），还要输入手机验证器上的 6 位验证码。密码泄露了，别人也登录不了。
            </div>
          </div>
        </div>
        <NAlert
          v-if="mfa.data.value?.enabled && mfa.data.value.recovery_codes_left <= 3"
          type="warning"
          :show-icon="false"
          class="low"
        >
          恢复码快用完了，建议重新生成一组并妥善保存。
        </NAlert>
        <div class="actions">
          <template v-if="mfa.data.value?.enabled">
            <NButton size="small" secondary @click="open('codes')">重新生成恢复码</NButton>
            <NButton size="small" quaternary @click="open('disable')">关闭两步验证</NButton>
          </template>
          <NButton v-else-if="mfa.isSuccess.value" size="small" type="primary" @click="open('enable')">开启两步验证</NButton>
        </div>
      </NSpin>
    </NCard>

    <NCard title="登录设备" size="small" data-testid="devices-card">
      <template #header-extra>
        <NPopconfirm v-if="others > 0" @positive-click="signOutOthers">
          <template #trigger>
            <NButton size="small" secondary :loading="busyDevice === 'others'">退出其他设备</NButton>
          </template>
          除了这台设备，其他 {{ others }} 台设备都会立即退出登录。
        </NPopconfirm>
      </template>
      <NSpin :show="devices.isLoading.value">
        <ul class="list">
          <li v-for="device in devices.data.value ?? []" :key="device.id" class="row" data-testid="device-row">
            <div class="who">
              <IconDeviceDesktop :size="22" stroke="1.6" class="tp-muted" />
              <div>
                <div class="line">
                  <strong>{{ describeUserAgent(device.user_agent) }}</strong>
                  <NTag v-if="device.current" size="small" type="primary" :bordered="false">当前设备</NTag>
                  <NTag v-if="device.mfa" size="small" type="success" :bordered="false">已过两步验证</NTag>
                </div>
                <div class="small tp-muted">
                  {{ METHOD_LABELS[device.method] ?? device.method }}
                  <template v-if="device.ip"> · {{ device.ip }}</template>
                  · 登录于 {{ formatDateTime(device.created_at) }}
                  <template v-if="device.last_seen_at"> · 最近活动 {{ formatTime(device.last_seen_at) }}</template>
                </div>
              </div>
            </div>
            <NPopconfirm v-if="!device.current" @positive-click="signOut(device)">
              <template #trigger>
                <NButton size="small" secondary :loading="busyDevice === device.id">退出登录</NButton>
              </template>
              这台设备会立即退出，需要重新登录。
            </NPopconfirm>
          </li>
        </ul>
      </NSpin>
    </NCard>

    <NCard title="最近的登录活动" size="small" data-testid="activity-card">
      <p class="tp-muted small intro">你的账号上发生的登录、失败的尝试和安全设置变化。看到不认识的记录，请立即修改密码并开启两步验证。</p>
      <NEmpty v-if="activity.isSuccess.value && !activity.data.value?.items.length" description="还没有记录" />
      <ol v-else class="list">
        <li v-for="e in activity.data.value?.items ?? []" :key="e.id" class="event" data-testid="activity-row">
          <time class="tp-muted">{{ formatDateTime(e.created_at) }}</time>
          <NTag v-if="e.failed" size="small" type="error" :bordered="false">{{ e.action_label }}</NTag>
          <strong v-else>{{ e.action_label }}</strong>
          <span v-if="securityDetails(e)">{{ securityDetails(e) }}</span>
          <span v-if="e.actor_id && e.actor_id !== e.user_id" class="tp-muted">由 {{ e.actor_name }} 操作</span>
          <span v-if="securitySource(e)" class="source tp-muted">{{ securitySource(e) }}</span>
        </li>
      </ol>
      <div v-if="activityPages > 1" class="pager">
        <NButton size="small" :disabled="activityPage === 0" @click="activityPage--">上一页</NButton>
        <span class="tp-muted">{{ activityPage + 1 }} / {{ activityPages }}</span>
        <NButton size="small" :disabled="activityPage + 1 >= activityPages" @click="activityPage++">下一页</NButton>
      </div>
    </NCard>
  </div>

  <NModal
    v-model:show="changing"
    preset="card"
    title="修改密码"
    :mask-closable="!passwordWorking"
    style="width: min(440px, 94vw)"
  >
    <NForm @submit.prevent="changePassword">
      <NFormItem label="当前密码">
        <NInput
          v-model:value="passwordForm.current"
          type="password"
          show-password-on="click"
          :input-props="{ autocomplete: 'current-password', 'aria-label': '当前密码' }"
        />
      </NFormItem>
      <NFormItem :label="`新密码（至少 ${MIN_PASSWORD} 位）`">
        <NInput
          v-model:value="passwordForm.next"
          type="password"
          show-password-on="click"
          :input-props="{ autocomplete: 'new-password', 'aria-label': '新密码' }"
        />
      </NFormItem>
      <NFormItem label="再输入一次新密码">
        <NInput
          v-model:value="passwordForm.repeat"
          type="password"
          show-password-on="click"
          :input-props="{ autocomplete: 'new-password', 'aria-label': '再输入一次新密码' }"
        />
      </NFormItem>
      <NAlert v-if="passwordError || passwordProblem" type="error" :show-icon="false" class="error">
        {{ passwordError || passwordProblem }}
      </NAlert>
      <NButton type="primary" block attr-type="submit" :loading="passwordWorking" :disabled="!passwordReady">修改密码</NButton>
    </NForm>
  </NModal>

  <NModal
    :show="dialog !== null"
    preset="card"
    :title="dialog === 'disable' ? '关闭两步验证' : dialog === 'codes' ? '重新生成恢复码' : '开启两步验证'"
    :mask-closable="stage !== 'codes'"
    :closable="stage !== 'codes'"
    style="width: min(520px, 94vw)"
    @update:show="(show: boolean) => !show && close()"
  >
    <!-- Step 1 (all three): confirm it is really the owner. -->
    <NForm v-if="stage === 'password'" @submit.prevent="dialog === 'enable' ? startEnable() : dialog === 'codes' ? resetCodes() : disable()">
      <p v-if="dialog === 'codes'" class="tp-muted small">生成新的一组后，之前的恢复码全部失效。</p>
      <p v-if="dialog === 'disable'" class="tp-muted small">关闭后，只要密码正确就能登录你的账号。</p>
      <NFormItem label="当前密码">
        <NInput
          v-model:value="password"
          type="password"
          show-password-on="click"
          :input-props="{ autocomplete: 'current-password', 'aria-label': '当前密码' }"
        />
      </NFormItem>
      <NFormItem v-if="dialog === 'disable'" label="验证码或恢复码">
        <NInput v-model:value="code" placeholder="6 位验证码，或一个恢复码" :input-props="{ autocomplete: 'one-time-code', 'aria-label': '验证码' }" />
      </NFormItem>
      <NAlert v-if="formError" type="error" :show-icon="false" class="error">{{ formError }}</NAlert>
      <NButton type="primary" block attr-type="submit" :loading="working" :disabled="!password || (dialog === 'disable' && !code.trim())">
        {{ dialog === 'disable' ? '关闭两步验证' : '继续' }}
      </NButton>
    </NForm>

    <!-- Step 2 (turning it on): scan, then enter the first code. -->
    <NForm v-else-if="stage === 'scan' && setup" @submit.prevent="confirmEnable">
      <ol class="steps">
        <li>在手机上打开验证器应用（Google Authenticator、Microsoft Authenticator、1Password、阿里云 App 等），扫描下面的二维码。</li>
        <li>输入验证器里 ThingPrism 显示的 6 位验证码。</li>
      </ol>
      <div class="qr">
        <NQrCode :value="setup.uri" :size="180" :padding="8" error-correction-level="M" data-testid="totp-qr" />
      </div>
      <p class="small tp-muted secret">
        不能扫码时，手动输入密钥：<code data-testid="totp-secret">{{ setup.secret }}</code>
      </p>
      <NFormItem label="验证码">
        <NInput
          v-model:value="code"
          placeholder="6 位数字"
          :maxlength="7"
          :input-props="{ autocomplete: 'one-time-code', inputmode: 'numeric', 'aria-label': '验证码' }"
        />
      </NFormItem>
      <NAlert v-if="formError" type="error" :show-icon="false" class="error">{{ formError }}</NAlert>
      <NButton type="primary" block attr-type="submit" :loading="working" :disabled="!code.trim()">开启</NButton>
    </NForm>

    <!-- Last step: the recovery codes, shown once. -->
    <div v-else-if="stage === 'codes'">
      <NAlert type="success" :show-icon="false" class="error">
        {{ dialog === 'enable' ? '两步验证已开启，其他设备已退出登录。' : '已生成新的恢复码，旧的全部失效。' }}
      </NAlert>
      <p class="small">
        请把下面的恢复码保存在安全的地方。手机丢了或验证器不能用时，每个恢复码可以代替验证码登录一次。<strong>关闭这个窗口后不会再显示。</strong>
      </p>
      <ul class="codes" data-testid="recovery-codes">
        <li v-for="c in codes" :key="c"><code>{{ c }}</code></li>
      </ul>
      <div class="actions">
        <NButton size="small" secondary @click="copyCodes">
          <template #icon><IconCopy :size="16" /></template>
          复制
        </NButton>
        <NButton size="small" secondary @click="downloadCodes">
          <template #icon><IconDownload :size="16" /></template>
          下载
        </NButton>
        <span class="grow" />
        <NButton size="small" type="primary" @click="close">我已保存</NButton>
      </div>
    </div>
  </NModal>
</template>

<style scoped>
.sections {
  display: grid;
  gap: 16px;
}

.state,
.who {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.on {
  color: var(--tp-primary);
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

.intro {
  margin: 0 0 8px;
}

.low,
.error {
  margin: 12px 0;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.grow {
  flex: 1;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--tp-border);
}

.row:first-child {
  border-top: 0;
}

.event {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--tp-border);
  font-size: 13px;
}

.event time {
  width: 150px;
  font-size: 12px;
}

.source {
  flex-basis: 100%;
  padding-left: 160px;
  font-size: 12px;
}

.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin-top: 12px;
}

.steps {
  margin: 0 0 12px;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.7;
}

.qr {
  display: flex;
  justify-content: center;
  margin: 8px 0;
}

.secret {
  text-align: center;
}

.secret code,
.codes code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  letter-spacing: 0.04em;
  overflow-wrap: anywhere;
}

.codes {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  margin: 12px 0;
  padding: 12px 16px;
  list-style: none;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

@media (max-width: 640px) {
  .event time {
    width: auto;
  }

  .source {
    padding-left: 0;
  }
}
</style>
