<script setup lang="ts">
import { NAlert, NButton, NDivider, NForm, NFormItem, NInput } from 'naive-ui'
import { computed, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/shared/api/client'

import { appPlatform, switchServerUrl } from '../phone/platform'
import AuthLayout from './AuthLayout.vue'
import {
  oauthErrorMessage,
  PROVIDER_ICONS,
  startOAuth,
  useAuthProviders,
  useRegistration,
  withoutOAuthParams,
  type OAuthProvider,
} from './oauth'
import { useSession } from './session'

const session = useSession()
const router = useRouter()
const route = useRoute()
const providers = useAuthProviders()
const registration = useRegistration()

/** In the mobile app: Google refuses sign-in inside an app's web view, so its button is left out. */
const inApp = appPlatform() !== null
const shownProviders = computed(() => (providers.data.value ?? []).filter((p) => !(inApp && p.id === 'google')))

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}

const form = reactive({ email: '', password: '' })
const submitting = ref(false)
const leaving = ref<OAuthProvider | null>(null)
const error = ref('')
/** There is no e-mail reset: an admin resets the password, or the server's CLI for the admin. */
const forgot = ref(false)

/** Two-step sign-in: after the password (or Google, GitHub, which come back with `?mfa=1`), the
 * account's authenticator code or a recovery code. */
const step = ref<'password' | 'code'>(route.query.mfa === '1' ? 'code' : 'password')
const code = ref('')
const useRecovery = ref(false)

// Back from Google or GitHub without signing in: say why, then drop the code from the address.
if (typeof route.query.oauth_error === 'string') {
  error.value = oauthErrorMessage(route.query.oauth_error)
  void router.replace({ query: withoutOAuthParams(route.query) })
}
if (route.query.mfa !== undefined) {
  const query = { ...route.query }
  delete query.mfa
  void router.replace({ query })
}

const redirectTarget = () => (typeof route.query.redirect === 'string' ? route.query.redirect : '/')

async function submit() {
  submitting.value = true
  error.value = ''
  try {
    if (await session.login(form.email, form.password)) {
      step.value = 'code'
      code.value = ''
      return
    }
    await router.replace(redirectTarget())
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '登录失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}

async function submitCode() {
  submitting.value = true
  error.value = ''
  try {
    await session.finishLogin(code.value.trim())
    await router.replace(redirectTarget())
  } catch (e) {
    if (e instanceof ApiError && e.code === 'mfa_expired') backToPassword()
    error.value = e instanceof ApiError ? e.message : '验证失败，请稍后重试'
    code.value = ''
  } finally {
    submitting.value = false
  }
}

function backToPassword() {
  step.value = 'password'
  useRecovery.value = false
  error.value = ''
}

async function signInWith(provider: OAuthProvider) {
  leaving.value = provider
  error.value = ''
  try {
    await startOAuth(provider, { redirect: redirectTarget() })
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '无法开始第三方登录，请稍后重试'
    leaving.value = null
  }
}
</script>

<template>
  <AuthLayout v-if="step === 'code'" title="两步验证" :subtitle="useRecovery ? '输入一个还没用过的恢复码' : '打开手机上的验证器，输入 ThingPrism 的 6 位验证码'">
    <NForm @submit.prevent="submitCode">
      <NFormItem :label="useRecovery ? '恢复码' : '验证码'">
        <NInput
          v-if="useRecovery"
          key="recovery"
          v-model:value="code"
          placeholder="xxxx-xxxx-xxxx-xxxx"
          :input-props="{ name: 'recovery-code', autocomplete: 'off', autocapitalize: 'off', spellcheck: false }"
        />
        <NInput
          v-else
          key="totp"
          v-model:value="code"
          placeholder="6 位数字"
          :maxlength="7"
          autofocus
          :input-props="{ name: 'one-time-code', autocomplete: 'one-time-code', inputmode: 'numeric' }"
        />
      </NFormItem>
      <NAlert v-if="error" type="error" :show-icon="false" style="margin-bottom: 20px">{{ error }}</NAlert>
      <NButton type="primary" size="large" block attr-type="submit" :loading="submitting" :disabled="!code.trim()">验证并登录</NButton>
    </NForm>
    <p class="switch tp-muted">
      <a href="#" @click.prevent="(useRecovery = !useRecovery), (code = ''), (error = '')">{{ useRecovery ? '使用验证器' : '使用恢复码' }}</a>
      ·
      <a href="#" @click.prevent="backToPassword">返回重新登录</a>
    </p>
    <p class="hint tp-muted">手机丢了、恢复码也用完了，请联系超级管理员重置两步验证。</p>
  </AuthLayout>

  <AuthLayout v-else title="登录" subtitle="使用工作区账号进入 ThingPrism">
    <NForm @submit.prevent="submit">
      <NFormItem label="邮箱">
        <NInput
          v-model:value="form.email"
          placeholder="you@example.com"
          :input-props="{ name: 'email', autocomplete: 'username', type: 'email', autocapitalize: 'off', spellcheck: false }"
        />
      </NFormItem>
      <NFormItem label="密码">
        <NInput
          v-model:value="form.password"
          type="password"
          show-password-on="click"
          placeholder="输入密码"
          :input-props="{ name: 'password', autocomplete: 'current-password' }"
        />
      </NFormItem>
      <NAlert v-if="error" type="error" :show-icon="false" style="margin-bottom: 20px">{{ error }}</NAlert>
      <NButton type="primary" size="large" block attr-type="submit" :loading="submitting">登录</NButton>
    </NForm>
    <p class="forgot-toggle">
      <button type="button" class="link muted" :aria-expanded="forgot" @click="forgot = !forgot">忘记密码？</button>
    </p>
    <p v-if="forgot" class="hint tp-muted forgot" data-testid="forgot-password">
      请平台管理员在「设置 → 平台管理 → 用户」里为你重置密码。管理员本人忘记时，在运行 ThingPrism 的服务器上执行
      <code>thingprism users reset-password 你的邮箱 --stdin</code>（Docker 部署在前面加 <code>docker compose exec thingprism</code>）。
    </p>

    <template v-if="shownProviders.length">
      <NDivider class="or">或</NDivider>
      <div class="providers">
        <NButton
          v-for="provider in shownProviders"
          :key="provider.id"
          size="large"
          block
          secondary
          :loading="leaving === provider.id"
          :disabled="leaving !== null && leaving !== provider.id"
          @click="signInWith(provider.id)"
        >
          <template #icon><component :is="PROVIDER_ICONS[provider.id]" :size="20" stroke="1.6" /></template>
          使用 {{ provider.name }} 登录
        </NButton>
      </div>
    </template>

    <p v-if="registration.data.value?.mode === 'open'" class="switch tp-muted">
      还没有账号？<RouterLink :to="{ name: 'register' }">注册</RouterLink>
    </p>
    <p v-else-if="registration.data.value?.mode === 'invite'" class="switch tp-muted">
      有注册码？<RouterLink :to="{ name: 'register' }">用注册码注册</RouterLink>
    </p>
    <p v-if="inApp" class="switch tp-muted">
      <button type="button" class="link" @click="switchServer">切换服务器</button>
    </p>
  </AuthLayout>
</template>

<style scoped>
.or {
  margin: 24px 0 20px;
  font-size: 13px;
  color: var(--tp-text-muted);
}

.providers {
  display: grid;
  gap: 12px;
}

.switch {
  margin: 20px 0 0;
  text-align: center;
  font-size: 14px;
}

.link {
  padding: 0;
  border: 0;
  background: none;
  color: var(--tp-primary);
  font: inherit;
  cursor: pointer;
}

.switch a {
  color: var(--tp-primary);
  font-weight: 600;
  text-decoration: none;
}

.hint {
  margin: 12px 0 0;
  text-align: center;
  font-size: 12px;
}

.forgot-toggle {
  margin: 10px 0 0;
  text-align: right;
  font-size: 13px;
}

.link.muted {
  color: var(--tp-text-muted);
}

.link.muted:hover {
  color: var(--tp-primary);
}

.forgot {
  margin-top: 6px;
  text-align: left;
  line-height: 1.7;
}

.forgot code {
  overflow-wrap: anywhere;
}
</style>
