<script setup lang="ts">
import { IonItem, IonLabel, IonList, IonNote, IonSegment, IonSegmentButton, IonToolbar } from '@ionic/vue'
import { IconSend } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { STATUS_TONE, STATUS_VIEWS, useJobs, type StatusView } from '@/features/publishing/api'
import { platformById, usePlatforms } from '@/features/variants/api'

import { useTime } from '../lib/time'
import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** 发布: the publish jobs by state (needing you, queued and scheduled, published, failed, all). */
const { t } = useI18n()
const time = useTime()
const route = useRoute()
const current = useCurrentWorkspace()
const client = useQueryClient()
const platforms = usePlatforms(() => current.id)

const views = STATUS_VIEWS.map((v) => v.key)
const view = ref<StatusView>('all')
watch(
  () => route.query.view,
  (value) => {
    if (typeof value === 'string' && (views as string[]).includes(value)) view.value = value as StatusView
  },
  { immediate: true },
)
const jobs = useJobs(() => current.id, () => ({ view: view.value, limit: 50 }))
const items = computed(() => jobs.data.value?.items ?? [])
</script>

<template>
  <Page :title="t('jobs.title')" large :refresh="() => client.invalidateQueries({ queryKey: ['publish-jobs'] })">
    <template #large>
      <IonToolbar>
        <IonSegment :value="view" scrollable @ion-change="view = $event.detail.value as StatusView">
          <IonSegmentButton v-for="key in views" :key="key" :value="key">
            <IonLabel>{{ t(`jobs.views.${key}`) }}</IonLabel>
          </IonSegmentButton>
        </IonSegment>
      </IonToolbar>
    </template>

    <div v-if="jobs.isSuccess.value && !items.length" class="empty">
      <IconSend :size="44" stroke="1.4" />
      <p>{{ t('jobs.empty') }}</p>
    </div>
    <IonList v-else inset class="list-inset" data-testid="phone-jobs">
      <IonItem v-for="job in items" :key="job.id" :router-link="`/jobs/${job.id}`" detail>
        <IonLabel>
          {{ job.title || job.work_title || t('common.untitled') }}
          <span class="detail-line">
            {{ platformById(platforms.data.value, job.platform)?.name ?? job.platform }} · {{ job.account_name }}
          </span>
          <span class="detail-line">
            {{ job.status === 'scheduled' && job.scheduled_at ? time.at(job.scheduled_at) : time.ago(job.updated_at) }}
          </span>
        </IonLabel>
        <IonNote slot="end" :color="TONE_COLOR[STATUS_TONE[job.status]]">{{ job.status_label }}</IonNote>
      </IonItem>
    </IonList>
  </Page>
</template>
