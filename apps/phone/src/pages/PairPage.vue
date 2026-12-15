<script setup lang="ts">
import { IonButton, IonContent, IonPage, IonSpinner, useIonRouter } from '@ionic/vue'
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { IN_APP, switchServerUrl } from '@/app/phoneApp'
import { ApiError, errorText } from '@/shared/api/client'

import { LOGO } from '../lib/logo'
import { pair as exchange, pairingCode } from '../lib/pair'

/**
 * /m/pair?code=…: the mobile app opens this after scanning a pairing QR code. The code becomes a
 * login session on this phone (no password: the member who made the code had signed in), then
 * 工作台 opens. A code works once and for ten minutes.
 */
const { t } = useI18n()
const route = useRoute()
const ionRouter = useIonRouter()
const session = useSession()
const error = ref('')
const working = ref(true)

async function pair() {
  const code = pairingCode(route.query)
  working.value = true
  error.value = ''
  if (!code) {
    error.value = t('pair.noCode')
    working.value = false
    return
  }
  try {
    await exchange(code)
    await session.load()
    ionRouter.navigate('/home', 'root', 'replace')
  } catch (failure) {
    // A network error may be retried; a refused code needs a new QR code.
    error.value = errorText(failure, t('pair.failed'))
    if (failure instanceof ApiError) history.replaceState(history.state, '', `${import.meta.env.BASE_URL}pair`)
  } finally {
    working.value = false
  }
}

onMounted(pair)

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}
</script>

<template>
  <IonPage>
    <IonContent class="grouped" :fullscreen="true">
      <div class="box">
        <img :src="LOGO" alt="" width="64" height="64" />
        <h1>{{ working ? t('pair.working') : error ? t('pair.title') : t('pair.done') }}</h1>
        <IonSpinner v-if="working" />
        <p v-else-if="error" class="muted" role="alert" data-testid="pair-error">{{ error }}</p>
      </div>
      <div v-if="!working && error" class="primary-action">
        <IonButton expand="block" router-link="/login" router-direction="root">{{ t('pair.password') }}</IonButton>
        <IonButton v-if="IN_APP" expand="block" fill="clear" @click="switchServer">{{ t('common.switchServer') }}</IonButton>
      </div>
    </IonContent>
  </IonPage>
</template>

<style scoped>
.box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: calc(env(safe-area-inset-top) + 72px) 32px 24px;
  text-align: center;
}

.box img {
  border-radius: 16px;
}

.box h1 {
  margin: 8px 0 0;
  font-size: 22px;
  font-weight: 700;
}

.box p {
  margin: 0;
  font-size: 15px;
  line-height: 1.5;
}
</style>
