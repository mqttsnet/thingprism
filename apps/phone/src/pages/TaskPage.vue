<script setup lang="ts">
import { IonButton, IonItem, IonLabel, IonList, IonListHeader, IonNote, IonSpinner } from '@ionic/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { decideStep, STATUS_TONE, useTask, type Step } from '@/features/agent/api'

import { confirm, failed, toast } from '../lib/feedback'
import { useTime } from '../lib/time'
import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** One AI task: its goal, result, and each step waiting for approval with 批准 and 拒绝. */
const { t } = useI18n()
const time = useTime()
const route = useRoute()
const current = useCurrentWorkspace()
const client = useQueryClient()
const taskId = computed(() => String(route.params.taskId))
const task = useTask(() => current.id, taskId)
const detail = computed(() => task.data.value)
const waiting = computed(() => (detail.value?.steps ?? []).filter((s) => s.status === 'waiting'))
const done = computed(() => (detail.value?.steps ?? []).filter((s) => s.kind !== 'model' && s.status !== 'waiting'))
const deciding = ref<string | null>(null)

async function decide(step: Step, approve: boolean) {
  if (
    !approve &&
    !(await confirm({ header: t('agent.declineTitle'), action: t('agent.decline'), cancel: t('common.cancel'), destructive: true }))
  ) {
    return
  }
  deciding.value = step.id
  try {
    await decideStep(current.id, taskId.value, step.id, approve)
    await toast(approve ? t('agent.approved') : t('agent.declined'), 'success')
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    deciding.value = null
    await Promise.all([client.invalidateQueries({ queryKey: ['agent-task'] }), client.invalidateQueries({ queryKey: ['agent-tasks'] })])
  }
}

function args(step: Step): string {
  return step.summary || JSON.stringify(step.arguments ?? {}, null, 1).slice(0, 400)
}
</script>

<template>
  <Page :title="t('agent.task')" back="/home/agent" :back-text="t('agent.title')">
    <div v-if="!detail" class="empty"><IonSpinner /></div>
    <template v-else>
      <div class="head">
        <h2>{{ detail.title }}</h2>
        <IonNote :color="TONE_COLOR[STATUS_TONE[detail.status]]">{{ detail.status_label }} · {{ time.ago(detail.updated_at) }}</IonNote>
        <p class="goal">{{ detail.goal }}</p>
      </div>

      <template v-if="waiting.length">
        <IonListHeader class="group-title">{{ t('agent.waiting') }}</IonListHeader>
        <IonList v-for="step in waiting" :key="step.id" inset class="list-inset" data-testid="phone-agent-step">
          <IonItem lines="full">
            <IonLabel class="ion-text-wrap">
              <strong>{{ step.tool_title || step.tool }}</strong>
              <span class="detail-line">{{ args(step) }}</span>
            </IonLabel>
          </IonItem>
          <div v-if="detail.can_decide" class="decide">
            <IonButton fill="clear" color="danger" :disabled="deciding === step.id" @click="decide(step, false)">
              {{ t('agent.decline') }}
            </IonButton>
            <IonButton :disabled="deciding === step.id" data-testid="phone-agent-approve" @click="decide(step, true)">
              {{ t('agent.approve') }}
            </IonButton>
          </div>
          <IonItem v-else lines="none"><IonLabel class="muted">{{ t('agent.cannotDecide') }}</IonLabel></IonItem>
        </IonList>
      </template>

      <template v-if="detail.result">
        <IonListHeader class="group-title">{{ t('agent.result') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem lines="none"><IonLabel class="ion-text-wrap result">{{ detail.result }}</IonLabel></IonItem>
        </IonList>
      </template>

      <template v-if="done.length">
        <IonListHeader class="group-title">{{ t('agent.steps') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="step in done" :key="step.id">
            <IonLabel class="ion-text-wrap">
              {{ step.tool_title || step.tool || step.text.slice(0, 80) }}
              <span v-if="step.summary" class="detail-line">{{ step.summary }}</span>
            </IonLabel>
          </IonItem>
        </IonList>
      </template>
    </template>
  </Page>
</template>

<style scoped>
.head {
  padding: 16px 20px 8px;
}

.head h2 {
  margin: 0 0 4px;
  font-size: 22px;
  font-weight: 700;
}

.goal {
  margin: 12px 0 16px;
  font-size: 15px;
  line-height: 1.5;
  white-space: pre-wrap;
}

.decide {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 4px 8px;
}

.result {
  white-space: pre-wrap;
}
</style>
