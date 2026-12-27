<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { inDesktopApp, letIn } from '@/shared/native/desktop'
import Icon from '@/shared/ui/Icon.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { appPlatform, switchServerUrl } from '../phone/platform'
import AuthLayout from './AuthLayout.vue'
import AuthNote from './AuthNote.vue'
import { oauthErrorMessage, startOAuth, useAuthProviders, useRegistration, withoutOAuthParams, type OAuthProvider } from './oauth'
import SecondStep from './SecondStep.vue'
import { useSession } from './session'

/** 登录: with e-mail and password, or with a provider this server offers. */
const session = useSession()
const router = useRouter()
const route = useRoute()
const providers = useAuthProviders()
const registration = useRegistration()

/** In the mobile app: Google refuses sign-in inside an app's web view, so its button is left out. */
const inApp = appPlatform() !== null
const shown = computed(() => (providers.data.value ?? []).filter((p) => !(inApp && p.id === 'google')))

const form = reactive({ email: '', password: '' })
const busy = ref(false)
const leaving = ref<OAuthProvider | null>(null)
const error = ref('')
/** There is no e-mail reset: an administrator resets the password, or the command line for the administrator. */
const forgot = ref(false)
/** Google and GitHub come back with `?mfa=1` when the account has a second step. */
const second = ref(route.query.mfa === '1')

// Back from Google or GitHub without signing in: say why, then drop the code from the address.
const rest = withoutOAuthParams(route.query)
delete rest.mfa
if (typeof route.query.oauth_error === 'string') error.value = oauthErrorMessage(route.query.oauth_error)
if (route.query.oauth_error !== undefined || route.query.mfa !== undefined) void router.replace({ query: rest })

const target = () => (typeof route.query.redirect === 'string' ? route.query.redirect : '/')
const enter = () => router.replace(target())

/** After a backup was put back, or when a session has ended: the app may let its owner in without asking. */
const letting = ref(inDesktopApp())
if (letting.value) void letIn(target()).then((on) => (letting.value = on))

async function submit() {
  busy.value = true
  error.value = ''
  try {
    if (await session.login(form.email, form.password)) second.value = true
    else await enter()
  } catch (e) {
    error.value = errorText(e, t('auth.failed'))
  } finally {
    busy.value = false
  }
}

function startAgain(message: string) {
  second.value = false
  error.value = message
}

async function signInWith(provider: OAuthProvider) {
  leaving.value = provider
  error.value = ''
  try {
    await startOAuth(provider, { redirect: target() })
  } catch (e) {
    error.value = errorText(e, t('auth.providerFailed'))
    leaving.value = null
  }
}

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}
</script>

<template>
  <SecondStep v-if="second && !letting" @done="enter" @back="startAgain" />
  <AuthLayout v-else-if="!letting" :title="t('auth.signIn')" :subtitle="t('auth.signInHint')">
    <form @submit.prevent="submit">
      <TextField v-model="form.email" type="email" name="email" :label="t('auth.email')" placeholder="you@example.com" autocomplete="username" autocapitalize="off" />
      <TextField v-model="form.password" type="password" name="password" :label="t('auth.password')" autocomplete="current-password" reveal />
      <AuthNote v-if="error">{{ error }}</AuthNote>
      <UiButton kind="primary" type="submit" wide class="submit" :loading="busy">{{ t('auth.signIn') }}</UiButton>
    </form>
    <p class="links">
      <UiButton kind="link" :aria-expanded="forgot" @click="forgot = !forgot">{{ t('auth.forgot') }}</UiButton>
      <RouterLink v-if="registration.data.value && registration.data.value.mode !== 'closed'" :to="{ name: 'register' }" class="tp-link">
        {{ t(registration.data.value.mode === 'open' ? 'auth.register' : 'auth.registerByCode') }}
      </RouterLink>
      <UiButton v-if="inApp" kind="link" @click="switchServer">{{ t('shell.switchServer') }}</UiButton>
    </p>
    <div v-if="forgot" class="tp-sub forgot" data-testid="forgot-password">
      <p>{{ t('auth.forgotAsk') }}</p>
      <p>{{ t('auth.forgotSelf') }}</p>
      <code>thingprism users reset-password you@example.com --stdin</code>
      <p>{{ t('auth.forgotDocker') }}</p>
    </div>

    <template v-if="shown.length">
      <p class="tp-sub or">{{ t('auth.or') }}</p>
      <div class="providers">
        <button
          v-for="provider in shown"
          :key="provider.id"
          type="button"
          :disabled="leaving !== null"
          :aria-busy="leaving === provider.id"
          @click="signInWith(provider.id)"
        >
          <Icon :name="provider.id" :size="18" />{{ t('auth.with', { provider: provider.name }) }}
        </button>
      </div>
    </template>
  </AuthLayout>
</template>

<style scoped>
.submit {
  margin-top: 20px;
}

.links {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px 20px;
  margin-top: 16px;
}

.forgot {
  display: grid;
  gap: 6px;
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

code {
  overflow-wrap: anywhere;
  font-family: var(--tp-mono);
  font-size: 12px;
  user-select: all;
}

.or {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 20px 0 14px;
}

.or::before,
.or::after {
  flex: 1;
  height: 1px;
  background: var(--tp-border);
  content: '';
}

.providers {
  display: grid;
  gap: 8px;
}

.providers button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  height: 42px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font-weight: 500;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

.providers button:hover {
  background: var(--tp-soft-strong);
}

.providers button:active {
  transform: scale(0.98);
  transition-duration: 0.06s;
}

.providers button:disabled {
  opacity: 0.55;
}
</style>
