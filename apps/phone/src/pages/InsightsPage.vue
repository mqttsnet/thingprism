<script setup lang="ts">
import { IonItem, IonLabel, IonList, IonListHeader, IonNote, IonSegment, IonSegmentButton, IonToolbar } from '@ionic/vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { fetchInsights } from '@/features/insights/api'

import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** 复盘, read only: what was published in the period and the platform numbers, by work and account. */
const { t } = useI18n()
const current = useCurrentWorkspace()
const client = useQueryClient()
const days = ref<7 | 30 | 90>(7)
const insights = useQuery({
  queryKey: computed(() => ['insights', current.id, 'phone', days.value]),
  queryFn: () => fetchInsights(current.id, { days: days.value, platform: null, accountId: null }),
  enabled: computed(() => !!current.id),
})
const data = computed(() => insights.data.value)

function number(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : value.toLocaleString()
}
</script>

<template>
  <Page :title="t('insights.title')" back="/home" :back-text="t('tabs.home')" :refresh="() => client.invalidateQueries({ queryKey: ['insights'] })">
    <template #toolbar>
      <IonToolbar>
        <IonSegment :value="String(days)" @ion-change="days = Number($event.detail.value) as 7 | 30 | 90">
          <IonSegmentButton value="7"><IonLabel>{{ t('insights.days', { count: 7 }) }}</IonLabel></IonSegmentButton>
          <IonSegmentButton value="30"><IonLabel>{{ t('insights.days', { count: 30 }) }}</IonLabel></IonSegmentButton>
          <IonSegmentButton value="90"><IonLabel>{{ t('insights.days', { count: 90 }) }}</IonLabel></IonSegmentButton>
        </IonSegment>
      </IonToolbar>
    </template>

    <template v-if="data">
      <IonListHeader class="group-title first">{{ t('insights.posts') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem><IonLabel>{{ t('insights.published') }}</IonLabel><IonNote slot="end">{{ number(data.totals.published) }}</IonNote></IonItem>
        <IonItem><IonLabel>{{ t('insights.pending') }}</IonLabel><IonNote slot="end">{{ number(data.totals.pending) }}</IonNote></IonItem>
        <IonItem><IonLabel>{{ t('insights.failed') }}</IonLabel><IonNote slot="end">{{ number(data.totals.failed) }}</IonNote></IonItem>
      </IonList>

      <template v-if="data.metrics.length">
        <IonListHeader class="group-title">{{ t('insights.metrics') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="m in data.metrics" :key="m.metric">
            <IonLabel>{{ m.label }}<span class="detail-line">{{ t('insights.sample', { count: m.posts }) }}</span></IonLabel>
            <IonNote slot="end">{{ number(m.value) }}</IonNote>
          </IonItem>
        </IonList>
      </template>

      <template v-if="data.works.length">
        <IonListHeader class="group-title">{{ t('insights.works') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="w in data.works.slice(0, 20)" :key="w.work_id ?? w.title" :router-link="w.work_id ? `/works/${w.work_id}` : undefined">
            <IonLabel class="ion-text-wrap">
              {{ w.title || t('common.untitled') }}
              <span class="detail-line">{{ t('insights.workLine', { published: w.published, accounts: w.accounts }) }}</span>
            </IonLabel>
          </IonItem>
        </IonList>
      </template>

      <template v-if="data.accounts.length">
        <IonListHeader class="group-title">{{ t('insights.accounts') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="a in data.accounts" :key="a.account_id">
            <IonLabel>{{ a.name }}<span class="detail-line">{{ a.status_label }}</span></IonLabel>
            <IonNote slot="end">{{ a.succeeded }} / {{ a.jobs }}</IonNote>
          </IonItem>
        </IonList>
      </template>
      <p class="group-footer">{{ t('insights.computer') }}</p>
    </template>
  </Page>
</template>

<style scoped>
.first {
  margin-top: 16px;
}
</style>
