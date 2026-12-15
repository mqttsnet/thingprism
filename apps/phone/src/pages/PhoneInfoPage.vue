<script setup lang="ts">
import { IonItem, IonLabel, IonList, IonListHeader, IonNote } from '@ionic/vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/shared/api/client'
import { describeUserAgent } from '@/shared/lib/userAgent'

import { useTime } from '../lib/time'
import Page from '../ui/Page.vue'

/**
 * 手机 App: how phones reach this server (the addresses a pairing code can carry, 允许手机连接 on a
 * desktop server) and the phones paired with your account. Codes are made on the computer.
 */
const { t } = useI18n()
const time = useTime()
const client = useQueryClient()
const info = useQuery({ queryKey: ['phone-info'], queryFn: () => unwrap(api.GET('/api/auth/phone')) })
const devices = useQuery({ queryKey: ['auth-sessions'], queryFn: () => unwrap(api.GET('/api/auth/sessions')) })
const paired = computed(() => (devices.data.value ?? []).filter((d) => d.method === 'pairing'))
const access = computed(() => info.data.value?.access)

function refresh() {
  return Promise.all([client.invalidateQueries({ queryKey: ['phone-info'] }), client.invalidateQueries({ queryKey: ['auth-sessions'] })])
}
</script>

<template>
  <Page :title="t('phone.title')" back="/me" :back-text="t('tabs.me')" :refresh="refresh">
    <p class="intro muted">{{ t('phone.intro') }}</p>

    <IonListHeader class="group-title">{{ t('phone.addresses') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem v-for="a in info.data.value?.addresses ?? []" :key="a.url">
        <IonLabel class="ion-text-wrap">
          {{ a.url }}
          <span class="detail-line">{{ t(`phone.kinds.${a.kind}`) }}<template v-if="a.interface"> · {{ a.interface }}</template></span>
        </IonLabel>
      </IonItem>
      <IonItem v-if="info.isSuccess.value && !info.data.value?.addresses.length" lines="none">
        <IonLabel class="ion-text-wrap muted">{{ t('phone.none') }}</IonLabel>
      </IonItem>
    </IonList>

    <template v-if="access">
      <IonListHeader class="group-title">{{ t('phone.access') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem>
          <IonLabel>{{ t('phone.accessState') }}</IonLabel>
          <IonNote slot="end" :color="access.running ? 'success' : access.error ? 'danger' : undefined">
            {{ access.running ? t('phone.on', { port: access.port }) : access.error ? t('phone.error', { port: access.port }) : t('phone.off') }}
          </IonNote>
        </IonItem>
      </IonList>
      <p class="group-footer">{{ t('phone.accessHint') }}</p>
    </template>

    <IonListHeader class="group-title">{{ t('phone.paired') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem v-for="d in paired" :key="d.id" router-link="/me/devices">
        <IonLabel>
          {{ describeUserAgent(d.user_agent) }}
          <span class="detail-line">{{ time.ago(d.created_at) }}</span>
        </IonLabel>
        <IonNote v-if="d.current" slot="end" color="success">{{ t('devices.this') }}</IonNote>
      </IonItem>
      <IonItem v-if="devices.isSuccess.value && !paired.length" lines="none">
        <IonLabel class="muted">{{ t('phone.noPaired') }}</IonLabel>
      </IonItem>
    </IonList>
  </Page>
</template>

<style scoped>
.intro {
  margin: 16px 20px 20px;
  font-size: 15px;
  line-height: 1.5;
}
</style>
