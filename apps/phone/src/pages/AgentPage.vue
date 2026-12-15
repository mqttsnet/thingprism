<script setup lang="ts">
import { IonBadge, IonItem, IonLabel, IonList, IonListHeader, IonNote } from '@ionic/vue'
import { IconRobotOff } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { STATUS_TONE, useTasks } from '@/features/agent/api'

import { useTime } from '../lib/time'
import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * AI 任务 on the phone: the tasks waiting for your approval first, then your recent ones. New tasks,
 * schedules and the full log are on the computer.
 */
const { t } = useI18n()
const time = useTime()
const current = useCurrentWorkspace()
const client = useQueryClient()
const waiting = useTasks(() => current.id, () => ({ mine: false, status: ['waiting' as const] }))
const recent = useTasks(() => current.id, () => ({ mine: true }))
const others = computed(() => (recent.data.value?.items ?? []).filter((task) => task.status !== 'waiting'))

function refresh() {
  return client.invalidateQueries({ queryKey: ['agent-tasks'] })
}
</script>

<template>
  <Page :title="t('agent.title')" back="/home" :back-text="t('tabs.home')" :refresh="refresh">
    <IonListHeader class="group-title first">{{ t('agent.waiting') }}</IonListHeader>
    <IonList inset class="list-inset" data-testid="phone-agent-waiting">
      <IonItem v-for="task in waiting.data.value?.items ?? []" :key="task.id" :router-link="`/home/agent/${task.id}`" detail>
        <IonLabel class="ion-text-wrap">
          {{ task.title }}
          <span class="detail-line">{{ task.created_by_name }} · {{ time.ago(task.updated_at) }}</span>
        </IonLabel>
        <IonBadge slot="end" color="warning">{{ task.waiting }}</IonBadge>
      </IonItem>
      <IonItem v-if="waiting.isSuccess.value && !waiting.data.value?.items.length" lines="none">
        <IonLabel class="muted">{{ t('agent.noneWaiting') }}</IonLabel>
      </IonItem>
    </IonList>

    <IonListHeader class="group-title">{{ t('agent.recent') }}</IonListHeader>
    <div v-if="recent.isSuccess.value && !others.length" class="empty">
      <IconRobotOff :size="44" stroke="1.4" />
      <p>{{ t('agent.empty') }}</p>
    </div>
    <IonList v-else inset class="list-inset">
      <IonItem v-for="task in others" :key="task.id" :router-link="`/home/agent/${task.id}`" detail>
        <IonLabel class="ion-text-wrap">
          {{ task.title }}
          <span class="detail-line">{{ time.ago(task.updated_at) }}</span>
        </IonLabel>
        <IonNote slot="end" :color="TONE_COLOR[STATUS_TONE[task.status]]">{{ task.status_label }}</IonNote>
      </IonItem>
    </IonList>
    <p class="group-footer">{{ t('agent.computer') }}</p>
  </Page>
</template>

<style scoped>
.first {
  margin-top: 16px;
}
</style>
