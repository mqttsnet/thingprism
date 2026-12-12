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

// Back from Google or GitHub without signing in: say why, then drop the code from the address.
if (typeof route.query.oauth_error === 'string') {
  error.value = oauthErrorMessage(route.query.oauth_error)
  void router.replace({ query: withoutOAuthParams(route.query) })
}

const redirectTarget = () => (typeof route.query.redirect === 'string' ? route.query.redirect : '/')

async function submit() {
  submitting.value = true
  error.value = ''
  try {
    await session.login(form.email, form.password)
    await router.replace(redirectTarget())
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '登录失败，请稍后重试'
  } finally {
    submitting.value = false
  }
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
  <AuthLayout title="登录" subtitle="使用工作区账号进入 ThingPrism">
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

    <p v-if="registration.data.value?.open" class="switch tp-muted">
      还没有账号？<RouterLink :to="{ name: 'register' }">注册</RouterLink>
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
</style>
