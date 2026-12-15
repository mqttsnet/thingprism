<script setup lang="ts">
import { IonBadge, IonButton, IonItem, IonLabel, IonList, IonListHeader, IonNote } from '@ionic/vue'
import {
  IconBell,
  IconChartHistogram,
  IconCircleCheck,
  IconRobot,
  IconSend,
  IconSpeakerphone,
  IconUserExclamation,
} from '@tabler/icons-vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { fetchJobs, fetchSummary } from '@/features/publishing/api'
import { api, unwrap } from '@/shared/api/client'

import { usePulse } from '../lib/pulse'
import { useTime } from '../lib/time'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * 工作台: what needs you (posts to finish or confirm, accounts that lost their login, AI steps
 * waiting for approval), today's queue, and the announcements in force.
 */
const { t } = useI18n()
const time = useTime()
const current = useCurrentWorkspace()
const client = useQueryClient()
const pulse = usePulse()

const publishing = computed(() => !!current.id && current.has('publishing'))
const ai = computed(() => !!current.id && current.has('ai') && current.can('editor'))

const summary = useQuery({
  queryKey: computed(() => ['publish-summary', current.id]),
  queryFn: () => fetchSummary(current.id),
  enabled: publishing,
  refetchInterval: 15_000,
})
const upcoming = useQuery({
  queryKey: computed(() => ['publish-jobs', current.id, 'phone-upcoming']),
  queryFn: () => fetchJobs(current.id, { view: 'active', order: 'upcoming', limit: 3 }),
  enabled: publishing,
  refetchInterval: 15_000,
})
const waiting = useQuery({
  queryKey: computed(() => ['agent-waiting', current.id]),
  queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/agent/waiting', { params: { path: { workspace_id: current.id } } })),
  enabled: ai,
  refetchInterval: 30_000,
})
const accounts = useQuery({
  queryKey: computed(() => ['accounts', current.id, { usable: true }]),
  queryFn: () =>
    unwrap(api.GET('/api/workspaces/{workspace_id}/accounts', { params: { path: { workspace_id: current.id }, query: { usable: true } } })),
  enabled: computed(() => !!current.id && current.has('accounts')),
  refetchInterval: 30_000,
})
const lostLogin = computed(
  () => (accounts.data.value ?? []).filter((a) => a.status === 'logged_out' || a.status === 'needs_verification').length,
)

const attention = computed(() => [
  { key: 'jobs', count: summary.data.value?.attention ?? 0, href: '/jobs?view=attention', icon: IconSend, tint: 'var(--ion-color-primary)' },
  { key: 'accounts', count: lostLogin.value, href: '/accounts', icon: IconUserExclamation, tint: 'var(--ion-color-warning)' },
  { key: 'agent', count: waiting.data.value ?? 0, href: '/home/agent', icon: IconRobot, tint: 'var(--ion-color-tertiary)' },
])
const anything = computed(() => attention.value.some((row) => row.count > 0))

const counts = computed(() => summary.data.value?.counts)
const inQueue = computed(() => (counts.value ? counts.value.scheduled + counts.value.queued + counts.value.running : 0))
const announcements = computed(() => pulse.data.value?.announcements ?? [])
const unread = computed(() => pulse.data.value?.unread ?? 0)

function refresh() {
  return Promise.all([
    client.invalidateQueries({ queryKey: ['publish-summary'] }),
    client.invalidateQueries({ queryKey: ['publish-jobs'] }),
    client.invalidateQueries({ queryKey: ['agent-waiting'] }),
    client.invalidateQueries({ queryKey: ['accounts'] }),
    client.invalidateQueries({ queryKey: ['phone-pulse'] }),
  ])
}
</script>

<template>
  <Page :title="t('home.title')" large :refresh="refresh">
    <template #end>
      <IonButton router-link="/home/notifications" :aria-label="t('inbox.title')" data-testid="home-inbox">
        <IconBell :size="24" stroke="1.8" />
        <IonBadge v-if="unread" color="danger" class="bell-badge">{{ unread > 99 ? '99+' : unread }}</IonBadge>
      </IonButton>
    </template>

    <p class="workspace muted">{{ current.workspace?.name }}</p>

    <IonListHeader class="group-title">{{ t('home.attention') }}</IonListHeader>
    <IonList inset class="list-inset" data-testid="home-attention">
      <template v-if="anything">
        <template v-for="row in attention" :key="row.key">
          <IonItem v-if="row.count" :router-link="row.href" detail>
            <span class="tile" :style="{ background: row.tint }"><component :is="row.icon" :size="18" stroke="2" /></span>
            <IonLabel>{{ t(`home.rows.${row.key}`) }}</IonLabel>
            <IonBadge slot="end" color="danger">{{ row.count }}</IonBadge>
          </IonItem>
        </template>
      </template>
      <IonItem v-else lines="none">
        <span class="tile" style="background: var(--ion-color-success)"><IconCircleCheck :size="18" stroke="2" /></span>
        <IonLabel>{{ t('home.nothing') }}</IonLabel>
      </IonItem>
    </IonList>

    <template v-if="publishing && counts">
      <IonListHeader class="group-title">{{ t('home.today') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem router-link="/jobs?view=done" detail>
          <IonLabel>{{ t('home.published') }}</IonLabel>
          <IonNote slot="end">{{ summary.data.value?.today_succeeded ?? 0 }}</IonNote>
        </IonItem>
        <IonItem router-link="/jobs?view=active" detail>
          <IonLabel>{{ t('home.queued') }}</IonLabel>
          <IonNote slot="end">{{ inQueue }}</IonNote>
        </IonItem>
        <IonItem v-for="job in upcoming.data.value?.items ?? []" :key="job.id" :router-link="`/jobs/${job.id}`" detail>
          <IonLabel>
            {{ job.title || job.work_title || t('common.untitled') }}
            <span class="detail-line">
              {{ job.account_name }} · {{ job.scheduled_at ? time.at(job.scheduled_at) : job.status_label }}
            </span>
          </IonLabel>
        </IonItem>
      </IonList>
    </template>

    <template v-if="announcements.length">
      <IonListHeader class="group-title">{{ t('home.announcements') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem v-for="item in announcements" :key="item.id" lines="full">
          <span class="tile" style="background: var(--ion-color-secondary)"><IconSpeakerphone :size="18" stroke="2" /></span>
          <IonLabel class="ion-text-wrap">
            {{ item.title }}
            <span v-if="item.body" class="detail-line">{{ item.body }}</span>
          </IonLabel>
        </IonItem>
      </IonList>
    </template>

    <IonListHeader class="group-title">{{ t('home.more') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem router-link="/home/notifications" detail>
        <span class="tile" style="background: var(--ion-color-danger)"><IconBell :size="18" stroke="2" /></span>
        <IonLabel>{{ t('inbox.title') }}</IonLabel>
        <IonNote v-if="unread" slot="end">{{ unread }}</IonNote>
      </IonItem>
      <IonItem v-if="ai" router-link="/home/agent" detail>
        <span class="tile" style="background: var(--ion-color-tertiary)"><IconRobot :size="18" stroke="2" /></span>
        <IonLabel>{{ t('agent.title') }}</IonLabel>
      </IonItem>
      <IonItem v-if="publishing" router-link="/home/insights" detail>
        <span class="tile" style="background: var(--ion-color-success)"><IconChartHistogram :size="18" stroke="2" /></span>
        <IonLabel>{{ t('insights.title') }}</IonLabel>
      </IonItem>
    </IonList>
  </Page>
</template>

<style scoped>
.workspace {
  margin: 0 20px 16px;
  font-size: 15px;
}

.bell-badge {
  position: absolute;
  top: 0;
  right: -6px;
  font-size: 10px;
}
</style>
