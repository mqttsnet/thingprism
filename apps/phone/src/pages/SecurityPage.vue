<script setup lang="ts">
import { alertController, IonButton, IonInput, IonItem, IonLabel, IonList, IonListHeader, IonNote } from '@ionic/vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useSession } from '@/app/auth/session'
import { api, unwrap } from '@/shared/api/client'
import { copyText } from '@/shared/lib/clipboard'

import { failed, toast } from '../lib/feedback'
import Page from '../ui/Page.vue'

/**
 * 账号安全: change the password, and turn two-step sign-in on (an authenticator app on this phone
 * or another device) or off.
 */
const { t } = useI18n()
const session = useSession()
const client = useQueryClient()
const mfa = useQuery({ queryKey: ['auth-mfa'], queryFn: () => unwrap(api.GET('/api/auth/mfa')) })

const MIN = 10
const current = ref('')
const next = ref('')
const repeat = ref('')
const changing = ref(false)
const problem = computed(() => {
  if (next.value && next.value.length < MIN) return t('security.tooShort', { count: MIN })
  if (repeat.value && repeat.value !== next.value) return t('security.mismatch')
  return ''
})
const canChange = computed(() => current.value && next.value.length >= MIN && next.value === repeat.value)

async function changePassword() {
  changing.value = true
  try {
    await unwrap(api.POST('/api/auth/password', { body: { current_password: current.value, new_password: next.value } }))
    current.value = next.value = repeat.value = ''
    await toast(t('security.changed'), 'success')
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    changing.value = false
  }
}

// ---------------------------------------------------------------- two-step sign-in

const setup = ref<{ secret: string; uri: string } | null>(null)
const code = ref('')
const codes = ref<string[]>([])

async function ask(header: string, inputs: { name: string; type: 'password' | 'text'; placeholder: string }[]) {
  const alert = await alertController.create({
    header,
    inputs,
    buttons: [
      { text: t('common.cancel'), role: 'cancel' },
      { text: t('common.continue'), role: 'confirm' },
    ],
  })
  await alert.present()
  const { role, data } = await alert.onDidDismiss<{ values: Record<string, string> }>()
  return role === 'confirm' ? (data?.values ?? null) : null
}

async function start() {
  const values = await ask(t('security.enterPassword'), [{ name: 'password', type: 'password', placeholder: t('security.password') }])
  if (!values) return
  try {
    setup.value = await unwrap(api.POST('/api/auth/mfa/totp', { body: { password: values.password ?? '' } }))
  } catch (error) {
    await failed(error, t('common.failed'))
  }
}

async function confirm() {
  try {
    const result = await unwrap(api.POST('/api/auth/mfa/totp/confirm', { body: { code: code.value.trim() } }))
    codes.value = result.codes
    setup.value = null
    code.value = ''
    await Promise.all([session.load(), client.invalidateQueries({ queryKey: ['auth-mfa'] })])
  } catch (error) {
    await failed(error, t('common.failed'))
  }
}

async function disable() {
  const values = await ask(t('security.disableTitle'), [
    { name: 'password', type: 'password', placeholder: t('security.password') },
    { name: 'code', type: 'text', placeholder: t('security.code') },
  ])
  if (!values) return
  try {
    await unwrap(api.POST('/api/auth/mfa/disable', { body: { password: values.password ?? '', code: values.code ?? '' } }))
    await Promise.all([session.load(), client.invalidateQueries({ queryKey: ['auth-mfa'] })])
    await toast(t('security.disabled'), 'success')
  } catch (error) {
    await failed(error, t('common.failed'))
  }
}

async function copyCodes() {
  await toast((await copyText(codes.value.join('\n'))) ? t('security.copied') : t('security.copyFailed'))
}
</script>

<template>
  <Page :title="t('security.title')" back="/me" :back-text="t('tabs.me')">
    <IonListHeader class="group-title first">{{ t('security.password') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem>
        <IonInput v-model="current" type="password" autocomplete="current-password" :label="t('security.current')" label-placement="stacked" />
      </IonItem>
      <IonItem>
        <IonInput v-model="next" type="password" autocomplete="new-password" :label="t('security.new')" label-placement="stacked" />
      </IonItem>
      <IonItem>
        <IonInput v-model="repeat" type="password" autocomplete="new-password" :label="t('security.repeat')" label-placement="stacked" />
      </IonItem>
    </IonList>
    <p class="group-footer">{{ problem || t('security.passwordHint') }}</p>
    <div class="primary-action">
      <IonButton expand="block" :disabled="!canChange || changing" @click="changePassword">{{ t('security.change') }}</IonButton>
    </div>

    <IonListHeader class="group-title">{{ t('security.mfa') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem>
        <IonLabel>{{ t('security.mfaState') }}</IonLabel>
        <IonNote slot="end" :color="mfa.data.value?.enabled ? 'success' : undefined">
          {{ mfa.data.value?.enabled ? t('security.mfaOn') : t('security.mfaOff') }}
        </IonNote>
      </IonItem>
      <IonItem v-if="mfa.data.value?.enabled">
        <IonLabel>{{ t('security.recoveryLeft') }}</IonLabel>
        <IonNote slot="end">{{ mfa.data.value.recovery_codes_left }}</IonNote>
      </IonItem>
      <IonItem v-if="mfa.data.value?.enabled" button @click="disable">
        <IonLabel color="danger">{{ t('security.disable') }}</IonLabel>
      </IonItem>
      <IonItem v-else-if="!setup" button @click="start">
        <IonLabel color="primary">{{ t('security.enable') }}</IonLabel>
      </IonItem>
    </IonList>

    <template v-if="setup">
      <IonListHeader class="group-title">{{ t('security.setup') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem :href="setup.uri" detail>
          <IonLabel color="primary">{{ t('security.openApp') }}</IonLabel>
        </IonItem>
        <IonItem>
          <IonLabel class="ion-text-wrap">
            {{ t('security.secret') }}
            <span class="detail-line secret">{{ setup.secret }}</span>
          </IonLabel>
        </IonItem>
        <IonItem>
          <IonInput v-model="code" inputmode="numeric" autocomplete="one-time-code" :label="t('security.code')" label-placement="stacked" />
        </IonItem>
      </IonList>
      <div class="primary-action">
        <IonButton expand="block" :disabled="code.trim().length < 6" @click="confirm">{{ t('security.confirm') }}</IonButton>
      </div>
    </template>

    <template v-if="codes.length">
      <IonListHeader class="group-title">{{ t('security.recovery') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem><IonLabel class="ion-text-wrap codes">{{ codes.join('  ') }}</IonLabel></IonItem>
        <IonItem button @click="copyCodes"><IonLabel color="primary">{{ t('security.copyCodes') }}</IonLabel></IonItem>
      </IonList>
      <p class="group-footer">{{ t('security.recoveryHint') }}</p>
    </template>
  </Page>
</template>

<style scoped>
.first {
  margin-top: 16px;
}

.secret,
.codes {
  font-family: ui-monospace, Menlo, monospace;
  letter-spacing: 0.04em;
}
</style>
