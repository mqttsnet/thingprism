<script setup lang="ts">
import {
  IonButton,
  IonContent,
  IonInput,
  IonItem,
  IonList,
  IonPage,
  IonSpinner,
  IonText,
  useIonRouter,
} from '@ionic/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { IN_APP, switchServerUrl } from '@/app/phoneApp'
import { ApiError, errorText } from '@/shared/api/client'

import { LOGO } from '../lib/logo'

/**
 * Sign in with an address and password, then the authenticator code when the account uses
 * two-step sign-in. In the app the server can be changed here. Pairing with a QR code needs no
 * password: it opens /pair instead.
 */
const { t } = useI18n()
const session = useSession()
const route = useRoute()
const ionRouter = useIonRouter()

const email = ref('')
const password = ref('')
const code = ref('')
const step = ref<'password' | 'code'>('password')
const working = ref(false)
const error = ref('')
const loadFailed = ref(false)
const host = globalThis.location?.host ?? ''

const ready = computed(() => (step.value === 'password' ? email.value.trim() && password.value : code.value.trim()))

async function retryLoad() {
  loadFailed.value = false
  try {
    await session.load()
    if (session.user) done()
  } catch {
    loadFailed.value = true
  }
}

if (!session.loaded) void retryLoad()

function done() {
  const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') ? route.query.redirect : '/home'
  ionRouter.navigate(redirect, 'root', 'replace')
}

async function submit() {
  if (!ready.value || working.value) return
  working.value = true
  error.value = ''
  try {
    if (step.value === 'password') {
      const needsCode = await session.login(email.value.trim(), password.value)
      if (needsCode) {
        step.value = 'code'
        return
      }
    } else {
      await session.finishLogin(code.value.trim())
    }
    password.value = ''
    code.value = ''
    done()
  } catch (failure) {
    error.value = errorText(failure, t('login.failed'))
    if (failure instanceof ApiError && failure.code === 'mfa_expired') step.value = 'password'
  } finally {
    working.value = false
  }
}

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}
</script>

<template>
  <IonPage>
    <IonContent class="grouped" :fullscreen="true">
      <div class="brand">
        <img :src="LOGO" alt="" width="64" height="64" />
        <h1>ThingPrism</h1>
        <p class="muted">{{ host }}</p>
      </div>

      <div v-if="!session.loaded && !loadFailed" class="center"><IonSpinner /></div>

      <template v-else-if="loadFailed">
        <p class="message">{{ t('login.unreachable') }}</p>
        <div class="primary-action">
          <IonButton expand="block" @click="retryLoad">{{ t('common.retry') }}</IonButton>
        </div>
      </template>

      <template v-else-if="session.setupRequired">
        <p class="message">{{ t('login.setup') }}</p>
      </template>

      <form v-else @submit.prevent="submit">
        <IonList inset class="list-inset">
          <template v-if="step === 'password'">
            <IonItem>
              <IonInput
                v-model="email"
                type="email"
                inputmode="email"
                autocomplete="username"
                autocapitalize="off"
                :label="t('login.email')"
                label-placement="stacked"
                :placeholder="t('login.emailPlaceholder')"
                data-testid="phone-login-email"
              />
            </IonItem>
            <IonItem>
              <IonInput
                v-model="password"
                type="password"
                autocomplete="current-password"
                :label="t('login.password')"
                label-placement="stacked"
                data-testid="phone-login-password"
                @keyup.enter="submit"
              />
            </IonItem>
          </template>
          <IonItem v-else>
            <IonInput
              v-model="code"
              inputmode="numeric"
              autocomplete="one-time-code"
              :label="t('login.code')"
              label-placement="stacked"
              :placeholder="t('login.codePlaceholder')"
              @keyup.enter="submit"
            />
          </IonItem>
        </IonList>
        <p v-if="step === 'code'" class="group-footer">{{ t('login.codeHint') }}</p>
        <IonText v-if="error" color="danger"><p class="error" role="alert">{{ error }}</p></IonText>
        <div class="primary-action">
          <IonButton expand="block" type="submit" :disabled="!ready || working" data-testid="phone-login-submit">
            <IonSpinner v-if="working" name="crescent" />
            <template v-else>{{ step === 'password' ? t('login.submit') : t('login.verify') }}</template>
          </IonButton>
        </div>
        <p class="hint muted">{{ t('login.pairHint') }}</p>
      </form>

      <div v-if="IN_APP" class="switch">
        <IonButton fill="clear" @click="switchServer">{{ t('common.switchServer') }}</IonButton>
      </div>
    </IonContent>
  </IonPage>
</template>

<style scoped>
.brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: calc(env(safe-area-inset-top) + 56px) 16px 28px;
  text-align: center;
}

.brand img {
  border-radius: 16px;
}

.brand h1 {
  margin: 8px 0 0;
  font-size: 28px;
  font-weight: 700;
}

.brand p {
  margin: 0;
  font-size: 15px;
}

.center {
  display: flex;
  justify-content: center;
  padding: 32px;
}

.message,
.error,
.hint {
  margin: 0 32px 16px;
  font-size: 15px;
  line-height: 1.5;
}

.hint {
  font-size: 13px;
  text-align: center;
}

.switch {
  display: flex;
  justify-content: center;
  padding-bottom: calc(env(safe-area-inset-bottom) + 16px);
}
</style>
