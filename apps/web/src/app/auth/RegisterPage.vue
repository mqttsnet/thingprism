<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput, NInputGroup, NResult } from 'naive-ui'
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, ApiError, unwrap } from '@/shared/api/client'

import AuthLayout from './AuthLayout.vue'
import { useRegistration } from './oauth'
import { useSession } from './session'

/**
 * Sign-up for platform users. How it goes depends on what the platform admins chose: closed (no
 * sign-up), by sign-up link or code only, or open (possibly waiting for an admin's approval; a valid
 * code skips the wait). With a mail server configured, the address is confirmed with an emailed code.
 * A sign-up link opens this page as /register?invite=<code>.
 */
const session = useSession()
const route = useRoute()
const router = useRouter()

const linkCode = typeof route.query.invite === 'string' ? route.query.invite.trim().slice(0, 40) : ''
const registration = useRegistration(linkCode)
const status = computed(() => registration.data.value)

const form = reactive({ email: '', code: '', invite: linkCode, display_name: '', password: '' })
const sending = ref(false)
const submitting = ref(false)
const error = ref('')
const notice = ref('')
/** Signed up, waiting for a platform admin: the account cannot sign in yet. */
const waiting = ref<string | null>(null)

const closed = computed(() => status.value?.mode === 'closed')
const byInvite = computed(() => status.value?.mode === 'invite')
const verify = computed(() => status.value?.email_verification ?? false)
// In open mode a code is optional (it skips the approval): the field shows when one came with the
// link or the visitor asks for it.
const askInvite = ref(false)
const showInvite = computed(() => byInvite.value || !!linkCode || askInvite.value)
const inviteRequired = computed(() => byInvite.value)
const domains = computed(() => status.value?.domains ?? [])
const domainHint = computed(() => domains.value.map((d) => `@${d}`).join('、'))

const subtitle = computed(() => {
  if (byInvite.value) return '凭注册链接或注册码创建账号'
  return verify.value ? '用邮箱验证码创建账号' : '创建你的账号'
})

// Seconds until another code may be requested.
const wait = ref(0)
let timer: ReturnType<typeof setInterval> | undefined
function countdown(seconds: number) {
  clearInterval(timer)
  wait.value = seconds
  timer = setInterval(() => {
    wait.value -= 1
    if (wait.value <= 0) clearInterval(timer)
  }, 1000)
}
onBeforeUnmount(() => clearInterval(timer))

function retryAfter(error: ApiError): number | undefined {
  const value = (error.details as { retry_after?: unknown } | undefined)?.retry_after
  return typeof value === 'number' ? value : undefined
}

function fail(e: unknown, fallback: string) {
  error.value = e instanceof ApiError ? e.message : fallback
  const seconds = e instanceof ApiError ? retryAfter(e) : undefined
  if (seconds) countdown(seconds)
}

const invite = () => form.invite.trim() || undefined

async function sendCode() {
  sending.value = true
  error.value = ''
  notice.value = ''
  const email = form.email.trim()
  try {
    const sent = await unwrap(api.POST('/api/register/code', { body: { email, invite: invite() } }))
    notice.value = `验证码已发到 ${email}，${Math.round(sent.expires_in / 60)} 分钟内有效。`
    countdown(sent.resend_after)
  } catch (e) {
    fail(e, '验证码发送失败，请稍后重试')
  } finally {
    sending.value = false
  }
}

const ready = computed(
  () =>
    !!form.email.trim() &&
    (!verify.value || form.code.trim().length === 6) &&
    (!inviteRequired.value || !!form.invite.trim()) &&
    !!form.display_name.trim() &&
    form.password.length >= 10,
)

async function submit() {
  if (!ready.value) return
  submitting.value = true
  error.value = ''
  try {
    const result = await session.register({
      email: form.email.trim(),
      code: verify.value ? form.code.trim() : undefined,
      invite: invite(),
      display_name: form.display_name.trim(),
      password: form.password,
    })
    if (result.pending) waiting.value = result.user.email
    else await router.replace('/')
  } catch (e) {
    fail(e, '注册失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthLayout title="注册" :subtitle="closed || waiting ? undefined : subtitle">
    <NResult
      v-if="waiting"
      status="success"
      title="注册成功，等待审核"
      :description="`管理员通过后，${waiting} 就可以登录了。`"
      class="result"
    >
      <template #footer>
        <RouterLink :to="{ name: 'login' }"><NButton type="primary">返回登录</NButton></RouterLink>
      </template>
    </NResult>

    <NResult
      v-else-if="registration.isSuccess.value && closed"
      status="info"
      title="暂未开放注册"
      description="请联系管理员为你创建账号。"
      class="result"
    >
      <template #footer>
        <RouterLink :to="{ name: 'login' }"><NButton type="primary">返回登录</NButton></RouterLink>
      </template>
    </NResult>

    <NForm v-else-if="registration.isSuccess.value" @submit.prevent="submit">
      <NAlert v-if="linkCode && status?.invite === false" type="warning" :show-icon="false" class="alert">
        这个注册链接无效、已用完或已过期。{{ byInvite ? '请向发给你链接的人要一个新的。' : '你仍然可以直接注册。' }}
      </NAlert>
      <NAlert v-else-if="status?.approval" type="info" :show-icon="false" class="alert">
        注册后需要平台管理员审核，通过后才能登录。有注册码的话填上，可以直接开始使用。
      </NAlert>

      <NFormItem v-if="showInvite" label="注册码" :required="inviteRequired">
        <NInput
          v-model:value="form.invite"
          placeholder="例如 ABCDE-FGHJK"
          maxlength="40"
          :input-props="{ name: 'invite', autocomplete: 'off', spellcheck: false, 'aria-label': '注册码' }"
        />
      </NFormItem>
      <NFormItem label="邮箱" :feedback="domainHint ? `仅限 ${domainHint} 邮箱` : undefined">
        <NInputGroup v-if="verify">
          <NInput
            v-model:value="form.email"
            placeholder="you@example.com"
            :input-props="{ name: 'email', autocomplete: 'email', type: 'email', autocapitalize: 'off', spellcheck: false }"
          />
          <NButton :loading="sending" :disabled="!form.email.trim() || wait > 0" @click="sendCode">
            {{ wait > 0 ? `${wait} 秒后重发` : '获取验证码' }}
          </NButton>
        </NInputGroup>
        <NInput
          v-else
          v-model:value="form.email"
          placeholder="you@example.com"
          :input-props="{ name: 'email', autocomplete: 'email', type: 'email' }"
        />
      </NFormItem>
      <NFormItem v-if="verify" label="验证码">
        <NInput
          v-model:value="form.code"
          placeholder="6 位数字"
          maxlength="6"
          :input-props="{ name: 'code', autocomplete: 'one-time-code', inputmode: 'numeric' }"
        />
      </NFormItem>
      <NFormItem label="名称">
        <NInput
          v-model:value="form.display_name"
          placeholder="别人看到的名字"
          maxlength="80"
          :input-props="{ name: 'display_name', autocomplete: 'name' }"
        />
      </NFormItem>
      <NFormItem label="密码" feedback="至少 10 个字符">
        <NInput
          v-model:value="form.password"
          type="password"
          show-password-on="click"
          placeholder="设置密码"
          :input-props="{ name: 'password', autocomplete: 'new-password' }"
        />
      </NFormItem>
      <NAlert v-if="notice && !error" type="success" :show-icon="false" class="alert">{{ notice }}</NAlert>
      <NAlert v-if="error" type="error" :show-icon="false" class="alert">{{ error }}</NAlert>
      <NButton type="primary" size="large" block attr-type="submit" :loading="submitting" :disabled="!ready">
        {{ status?.approval && !form.invite.trim() ? '提交注册' : '注册并进入' }}
      </NButton>
      <p v-if="!showInvite" class="switch tp-muted">
        <a href="#" @click.prevent="askInvite = true">我有注册码</a>
      </p>
    </NForm>

    <p v-if="!waiting" class="switch tp-muted">已有账号？<RouterLink :to="{ name: 'login' }">登录</RouterLink></p>
  </AuthLayout>
</template>

<style scoped>
.result {
  margin-top: 24px;
}

.alert {
  margin-bottom: 20px;
}

.switch {
  margin: 20px 0 0;
  text-align: center;
  font-size: 14px;
}

.switch a {
  color: var(--tp-primary);
  font-weight: 600;
  text-decoration: none;
}
</style>
