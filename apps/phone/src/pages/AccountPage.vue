<script setup lang="ts">
import { alertController, IonItem, IonLabel, IonList, IonListHeader, IonNote, IonSpinner, useIonRouter } from '@ionic/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import {
  confirmExit,
  LEASE_LABELS,
  pauseAccount,
  resumeAccount,
  startSession,
  STATUS_TONE,
  useAccounts,
  useRefreshAccounts,
} from '@/features/accounts/api'
import { platformById, usePlatforms } from '@/features/variants/api'

import { failed, toast } from '../lib/feedback'
import { useTime } from '../lib/time'
import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * One account granted to you: its login state, 检查登录, 登录 (scan-code login through the remote
 * browser), 接管浏览器, and pausing or resuming its publishing. Adding, importing, editing and
 * authorizing official-API accounts are on the computer.
 */
const { t } = useI18n()
const time = useTime()
const route = useRoute()
const ionRouter = useIonRouter()
const current = useCurrentWorkspace()
const refresh = useRefreshAccounts()
const platforms = usePlatforms(() => current.id)
const accounts = useAccounts(() => current.id, { usable: true })
const accountId = computed(() => String(route.params.accountId))
const account = computed(() => accounts.data.value?.find((a) => a.id === accountId.value))
const platform = computed(() => platformById(platforms.data.value, account.value?.platform))
const acting = ref(false)
const canAct = computed(() => current.can('operator') && !!account.value?.can_use)

async function act(task: () => Promise<unknown>, done: string) {
  acting.value = true
  try {
    await task()
    await toast(done, 'success')
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    acting.value = false
    await refresh()
  }
}

async function open(kind: 'login' | 'takeover') {
  const a = account.value
  if (!a) return
  acting.value = true
  try {
    const session = await startSession(current.id, a.id, kind)
    ionRouter.push(`/accounts/${a.id}/browser/${session.id}`)
  } catch (error) {
    await failed(error, t('account.browserFailed'))
  } finally {
    acting.value = false
  }
}

async function pause() {
  const a = account.value
  if (!a) return
  const alert = await alertController.create({
    header: t('account.pauseTitle'),
    message: t('account.pauseText'),
    inputs: [{ name: 'reason', placeholder: t('account.reason') }],
    buttons: [
      { text: t('common.cancel'), role: 'cancel' },
      { text: t('account.pause'), role: 'confirm' },
    ],
  })
  await alert.present()
  const { role, data } = await alert.onDidDismiss<{ values: { reason?: string } }>()
  if (role === 'confirm') await act(() => pauseAccount(current.id, a.id, data?.values.reason ?? ''), t('account.paused'))
}
</script>

<template>
  <Page :title="account?.name ?? t('accounts.title')" back="/accounts" :back-text="t('tabs.accounts')" :refresh="refresh">
    <div v-if="!account" class="empty"><IonSpinner /></div>
    <template v-else>
      <IonListHeader class="group-title first">{{ platform?.name ?? account.platform }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem>
          <IonLabel>{{ t('account.status') }}</IonLabel>
          <IonNote slot="end" :color="TONE_COLOR[STATUS_TONE[account.status]]" data-testid="phone-account-status">{{ account.status_label }}</IonNote>
        </IonItem>
        <IonItem v-if="account.status_reason && account.status !== 'active'">
          <IonLabel class="ion-text-wrap muted">{{ account.status_reason }}</IonLabel>
        </IonItem>
        <IonItem v-if="account.paused">
          <IonLabel class="ion-text-wrap">
            {{ t('account.pausedNow') }}
            <span v-if="account.paused_reason" class="detail-line">{{ account.paused_reason }}</span>
          </IonLabel>
        </IonItem>
        <IonItem v-if="account.lease">
          <IonLabel>{{ LEASE_LABELS[account.lease.holder_kind] }}</IonLabel>
          <IonNote slot="end">{{ account.lease.holder_user_name ?? '' }}</IonNote>
        </IonItem>
        <IonItem v-if="account.last_login_at">
          <IonLabel>{{ t('account.lastLogin') }}</IonLabel>
          <IonNote slot="end">{{ time.ago(account.last_login_at) }}</IonNote>
        </IonItem>
        <IonItem v-if="account.last_checked_at">
          <IonLabel>{{ t('account.lastChecked') }}</IonLabel>
          <IonNote slot="end">{{ time.ago(account.last_checked_at) }}</IonNote>
        </IonItem>
        <IonItem v-if="!account.official && account.environment.runner_name">
          <IonLabel>{{ t('account.runner') }}</IonLabel>
          <IonNote slot="end" :color="account.environment.runner_online ? undefined : 'danger'">
            {{ account.environment.runner_name }}{{ account.environment.runner_online ? '' : ` · ${t('account.offline')}` }}
          </IonNote>
        </IonItem>
      </IonList>

      <template v-if="canAct">
        <IonListHeader class="group-title">{{ t('account.actions') }}</IonListHeader>
        <IonList v-if="!account.official" inset class="list-inset" data-testid="phone-account-actions">
          <IonItem button :disabled="acting || account.checking" @click="act(() => startSession(current.id, account!.id, 'check'), t('account.checkStarted'))">
            <IonLabel color="primary">{{ account.checking ? t('accounts.checking') : t('account.check') }}</IonLabel>
          </IonItem>
          <IonItem button :disabled="acting" detail data-testid="phone-account-login" @click="open('login')">
            <IonLabel color="primary">{{ t('account.login') }}<span class="detail-line">{{ t('account.loginHint') }}</span></IonLabel>
          </IonItem>
          <IonItem button :disabled="acting" detail @click="open('takeover')">
            <IonLabel color="primary">{{ t('account.takeover') }}</IonLabel>
          </IonItem>
          <IonItem v-if="account.environment.exit_changed" button :disabled="acting" @click="act(() => confirmExit(current.id, account!.id), t('account.exitConfirmed'))">
            <IonLabel color="primary" class="ion-text-wrap">
              {{ t('account.confirmExit') }}
              <span class="detail-line">{{ account.environment.previous_exit_ip }} → {{ account.environment.exit_ip }}</span>
            </IonLabel>
          </IonItem>
        </IonList>
        <p v-else class="group-footer top">{{ t('account.official') }}</p>
        <IonList inset class="list-inset">
          <IonItem v-if="account.paused" button :disabled="acting" @click="act(() => resumeAccount(current.id, account!.id), t('account.resumed'))">
            <IonLabel color="primary">{{ t('account.resume') }}</IonLabel>
          </IonItem>
          <IonItem v-else button :disabled="acting" @click="pause">
            <IonLabel color="danger">{{ t('account.pause') }}</IonLabel>
          </IonItem>
        </IonList>
      </template>
      <p v-else class="group-footer">{{ t('account.readOnly') }}</p>
    </template>
  </Page>
</template>

<style scoped>
.first {
  margin-top: 16px;
}

.top {
  margin-top: 0;
}
</style>
