<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput, NInputGroup, NResult } from 'naive-ui'
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { api, ApiError, unwrap } from '@/shared/api/client'

import AuthLayout from './AuthLayout.vue'
import { useRegistration } from './oauth'
import { useSession } from './session'

const session = useSession()
const router = useRouter()
const registration = useRegistration()

const form = reactive({ email: '', code: '', display_name: '', password: '' })
const sending = ref(false)
const submitting = ref(false)
const error = ref('')
const notice = ref('')

const domains = computed(() => registration.data.value?.domains ?? [])
const domainHint = computed(() => domains.value.map((d) => `@${d}`).join('、'))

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

async function sendCode() {
  sending.value = true
  error.value = ''
  notice.value = ''
  const email = form.email.trim()
  try {
    const sent = await unwrap(api.POST('/api/register/code', { body: { email } }))
    notice.value = `验证码已发到 ${email}，${Math.round(sent.expires_in / 60)} 分钟内有效。`
    countdown(sent.resend_after)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '验证码发送失败，请稍后重试'
    const seconds = e instanceof ApiError ? retryAfter(e) : undefined
    if (seconds) countdown(seconds)
  } finally {
    sending.value = false
  }
}

async function submit() {
  submitting.value = true
  error.value = ''
  try {
    await session.register({
      email: form.email.trim(),
      code: form.code.trim(),
      display_name: form.display_name.trim(),
      password: form.password,
    })
    await router.replace('/')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '注册失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthLayout title="注册" subtitle="用邮箱验证码创建 ThingPrism 账号">
    <NResult
      v-if="registration.isSuccess.value && !registration.data.value?.open"
      status="info"
      title="暂未开放注册"
      description="请联系管理员为你创建账号。"
      class="closed"
    >
      <template #footer>
        <RouterLink :to="{ name: 'login' }"><NButton type="primary">返回登录</NButton></RouterLink>
      </template>
    </NResult>

    <NForm v-else @submit.prevent="submit">
      <NFormItem label="邮箱" :feedback="domainHint ? `仅限 ${domainHint} 邮箱` : undefined">
        <NInputGroup>
          <NInput
            v-model:value="form.email"
            placeholder="you@example.com"
            :input-props="{ name: 'email', autocomplete: 'email', type: 'email', autocapitalize: 'off', spellcheck: false }"
          />
          <NButton :loading="sending" :disabled="!form.email.trim() || wait > 0" @click="sendCode">
            {{ wait > 0 ? `${wait} 秒后重发` : '获取验证码' }}
          </NButton>
        </NInputGroup>
      </NFormItem>
      <NFormItem label="验证码">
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
      <NButton
        type="primary"
        size="large"
        block
        attr-type="submit"
        :loading="submitting"
        :disabled="!form.email.trim() || form.code.trim().length !== 6 || !form.display_name.trim() || form.password.length < 10"
      >
        注册并进入
      </NButton>
    </NForm>

    <p class="switch tp-muted">已有账号？<RouterLink :to="{ name: 'login' }">登录</RouterLink></p>
  </AuthLayout>
</template>

<style scoped>
.closed {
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
