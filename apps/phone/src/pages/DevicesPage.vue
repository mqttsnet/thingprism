<script setup lang="ts">
import { actionSheetController, IonItem, IonLabel, IonList, IonNote } from '@ionic/vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { describeUserAgent } from '@/shared/lib/userAgent'

import { failed, toast } from '../lib/feedback'
import { useTime } from '../lib/time'
import Page from '../ui/Page.vue'

/** 登录设备: where you are signed in (paired phones say so), with sign-out per device. */
const { t } = useI18n()
const time = useTime()
const client = useQueryClient()
const devices = useQuery({ queryKey: ['auth-sessions'], queryFn: () => unwrap(api.GET('/api/auth/sessions')) })
const others = computed(() => (devices.data.value ?? []).filter((d) => !d.current).length)

async function manage(device: Schemas['SessionOut']) {
  if (device.current) return
  const sheet = await actionSheetController.create({
    header: describeUserAgent(device.user_agent),
    buttons: [
      { text: t('devices.signOut'), role: 'destructive' },
      { text: t('common.cancel'), role: 'cancel' },
    ],
  })
  await sheet.present()
  if ((await sheet.onDidDismiss()).role !== 'destructive') return
  try {
    await unwrap(api.DELETE('/api/auth/sessions/{session_id}', { params: { path: { session_id: device.id } } }))
    await toast(t('devices.signedOut'), 'success')
  } catch (error) {
    await failed(error, t('common.failed'))
  }
  await client.invalidateQueries({ queryKey: ['auth-sessions'] })
}

async function signOutOthers() {
  const sheet = await actionSheetController.create({
    header: t('devices.othersText', { count: others.value }),
    buttons: [
      { text: t('devices.others'), role: 'destructive' },
      { text: t('common.cancel'), role: 'cancel' },
    ],
  })
  await sheet.present()
  if ((await sheet.onDidDismiss()).role !== 'destructive') return
  try {
    await unwrap(api.POST('/api/auth/sessions/sign-out-others'))
  } catch (error) {
    await failed(error, t('common.failed'))
  }
  await client.invalidateQueries({ queryKey: ['auth-sessions'] })
}
</script>

<template>
  <Page :title="t('devices.title')" back="/me" :back-text="t('tabs.me')" :refresh="() => client.invalidateQueries({ queryKey: ['auth-sessions'] })">
    <IonList inset class="list-inset first" data-testid="phone-devices">
      <IonItem v-for="d in devices.data.value ?? []" :key="d.id" :button="!d.current" :detail="false" @click="manage(d)">
        <IonLabel class="ion-text-wrap">
          {{ describeUserAgent(d.user_agent) }}
          <span class="detail-line">
            {{ d.method === 'pairing' ? t('devices.paired') : t('devices.signedIn') }} {{ time.ago(d.created_at) }}<template v-if="d.ip"> · {{ d.ip }}</template>
          </span>
        </IonLabel>
        <IonNote v-if="d.current" slot="end" color="success">{{ t('devices.this') }}</IonNote>
        <IonNote v-else-if="d.last_seen_at" slot="end">{{ time.ago(d.last_seen_at) }}</IonNote>
      </IonItem>
    </IonList>
    <IonList v-if="others" inset class="list-inset">
      <IonItem button :detail="false" @click="signOutOthers">
        <IonLabel color="danger" class="ion-text-center">{{ t('devices.others') }}</IonLabel>
      </IonItem>
    </IonList>
  </Page>
</template>

<style scoped>
.first {
  margin-top: 16px;
}
</style>
