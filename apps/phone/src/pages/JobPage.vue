<script setup lang="ts">
import { alertController, IonButton, IonItem, IonLabel, IonList, IonListHeader, IonNote, IonSpinner, useIonRouter } from '@ionic/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { assetUrl } from '@/features/media/api'
import {
  cancelJob,
  confirmJob,
  finishByHand,
  rescheduleJob,
  retryJob,
  STATUS_TONE,
  useJob,
  useRefreshJobs,
} from '@/features/publishing/api'
import { platformById, usePlatforms } from '@/features/variants/api'
import { copyText } from '@/shared/lib/clipboard'

import { confirm, failed, toast } from '../lib/feedback'
import { useTime } from '../lib/time'
import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * One publish job and its next step: publish a filled-in post on the platform (remote browser),
 * say whether an uncertain one went out (待人工确认), retry, cancel, publish now or at another time.
 * A job that may have reached the platform is never retried without the member saying they checked.
 */
const { t, te } = useI18n()
const time = useTime()
const route = useRoute()
const ionRouter = useIonRouter()
const current = useCurrentWorkspace()
const refresh = useRefreshJobs()
const platforms = usePlatforms(() => current.id)
const jobId = computed(() => String(route.params.jobId))
const detail = useJob(() => current.id, jobId)
const job = computed(() => detail.data.value)
const acting = ref(false)

const canAct = computed(() => !!job.value?.can_act && current.can('operator'))
const manual = computed(() => job.value?.status === 'awaiting_confirmation' && job.value.phase === 'manual')
const ready = computed(() => manual.value && job.value?.mode === 'semi')
const unsure = computed(() => job.value?.status === 'awaiting_confirmation' && job.value.phase !== 'manual')
const platformName = computed(() => platformById(platforms.data.value, job.value?.platform)?.name ?? job.value?.platform ?? '')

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

async function retry() {
  const j = job.value
  if (!j) return
  if (!j.needs_review) return act(() => retryJob(current.id, j.id), t('job.requeued'))
  const ok = await confirm({
    header: t('job.reviewTitle'),
    message: t('job.reviewText', { attempt: j.attempts }),
    action: t('job.reviewRetry'),
    cancel: t('job.reviewLook'),
  })
  if (ok) await act(() => retryJob(current.id, j.id, j.attempts), t('job.requeued'))
}

async function refill() {
  const j = job.value
  if (!j) return
  const ok = await confirm({ header: t('job.refillTitle'), message: t('job.refillText'), action: t('job.refill'), cancel: t('common.cancel') })
  if (ok) await act(() => retryJob(current.id, j.id, j.attempts), t('job.refilled'))
}

async function published() {
  const j = job.value
  if (!j) return
  const alert = await alertController.create({
    header: t('job.publishedTitle'),
    message: t('job.publishedText'),
    inputs: [{ name: 'url', type: 'url', placeholder: t('job.urlPlaceholder') }],
    buttons: [
      { text: t('common.cancel'), role: 'cancel' },
      { text: t('job.publishedConfirm'), role: 'confirm' },
    ],
  })
  await alert.present()
  const { role, data } = await alert.onDidDismiss<{ values: { url?: string } }>()
  if (role === 'confirm') await act(() => confirmJob(current.id, j.id, true, j.attempts, data?.values.url), t('job.markedPublished'))
}

async function notPublished() {
  const j = job.value
  if (j) await act(() => confirmJob(current.id, j.id, false, j.attempts), t('job.markedNotPublished'))
}

async function cancel() {
  const j = job.value
  if (!j) return
  const ok = await confirm({ header: t('job.cancelTitle'), action: t('job.cancel'), cancel: t('common.back'), destructive: true })
  if (ok) await act(() => cancelJob(current.id, j.id), t('job.cancelled'))
}

async function reschedule() {
  const j = job.value
  if (!j) return
  const alert = await alertController.create({
    header: t('job.rescheduleTitle'),
    inputs: [{ name: 'at', type: 'datetime-local' }],
    buttons: [
      { text: t('common.cancel'), role: 'cancel' },
      { text: t('common.save'), role: 'confirm' },
    ],
  })
  await alert.present()
  const { role, data } = await alert.onDidDismiss<{ values: { at?: string } }>()
  const at = data?.values.at
  if (role === 'confirm' && at) await act(() => rescheduleJob(current.id, j.id, new Date(at).toISOString()), t('job.rescheduled'))
}

async function finish() {
  const j = job.value
  if (!j) return
  try {
    const session = await finishByHand(current.id, j.id)
    ionRouter.push(`/jobs/${j.id}/browser/${session.id}`)
  } catch (error) {
    await failed(error, t('job.browserFailed'))
  }
}

function outcome(value: string | null): string {
  if (!value) return t('job.inProgress')
  return te(`job.outcomes.${value}`) ? t(`job.outcomes.${value}`) : value
}

async function copy(text: string) {
  await toast((await copyText(text)) ? t('job.copied') : t('job.copyFailed'), 'medium')
}
</script>

<template>
  <Page :title="t('job.title')" back="/jobs" :back-text="t('tabs.jobs')" :refresh="refresh">
    <div v-if="!job" class="empty"><IonSpinner /></div>
    <template v-else>
      <div class="head">
        <h2>{{ job.title || job.work_title || t('common.untitled') }}</h2>
        <IonNote :color="TONE_COLOR[STATUS_TONE[job.status]]" data-testid="phone-job-status">{{ job.status_label }}</IonNote>
        <p class="muted">
          {{ platformName }} · {{ job.account_name }}<br />
          <template v-if="job.status === 'scheduled' && job.scheduled_at">{{ t('job.scheduled', { time: time.at(job.scheduled_at) }) }}</template>
          <template v-else-if="job.finished_at">{{ t('job.finished', { time: time.at(job.finished_at) }) }}</template>
          <template v-else>{{ t('job.created', { time: time.at(job.created_at) }) }}</template>
        </p>
      </div>

      <IonList v-if="job.message || job.waiting" inset class="list-inset">
        <IonItem lines="none">
          <IonLabel class="ion-text-wrap">
            <strong v-if="ready">{{ t('job.ready') }}</strong>
            <strong v-else-if="manual">{{ t('job.manual') }}</strong>
            <strong v-else-if="unsure">{{ t('job.unsure') }}</strong>
            <span class="detail-line">{{ job.waiting || job.message }}</span>
            <span v-if="ready" class="detail-line">{{ t('job.readyHint') }}</span>
            <span v-else-if="unsure" class="detail-line">{{ t('job.unsureHint') }}</span>
          </IonLabel>
        </IonItem>
        <IonItem v-if="job.status === 'succeeded' && job.receipt_url" :href="job.receipt_url" target="_blank" detail>
          <IonLabel color="primary">{{ t('job.receipt') }}</IonLabel>
        </IonItem>
      </IonList>

      <template v-if="canAct">
        <div v-if="job.status === 'awaiting_confirmation'" class="primary-action" data-testid="phone-job-actions">
          <IonButton v-if="manual" expand="block" :disabled="acting" @click="finish">{{ ready ? t('job.openPublish') : t('job.openFinish') }}</IonButton>
          <IonButton expand="block" :fill="manual ? 'outline' : 'solid'" :disabled="acting" data-testid="phone-job-published" @click="published">
            {{ t('job.markPublished') }}
          </IonButton>
          <IonButton v-if="ready" expand="block" fill="clear" :disabled="acting" @click="refill">{{ t('job.refill') }}</IonButton>
          <IonButton v-else expand="block" fill="clear" :disabled="acting" @click="notPublished">{{ t('job.markNotPublished') }}</IonButton>
          <IonButton v-if="!manual" expand="block" fill="clear" :disabled="acting" @click="finish">{{ t('job.openLook') }}</IonButton>
          <IonButton expand="block" fill="clear" color="danger" :disabled="acting" @click="cancel">{{ t('job.giveUp') }}</IonButton>
        </div>
        <div v-else-if="job.status === 'scheduled' || job.status === 'queued'" class="primary-action">
          <IonButton v-if="job.status === 'scheduled'" expand="block" :disabled="acting" @click="act(() => rescheduleJob(current.id, job!.id, null), t('job.now'))">
            {{ t('job.publishNow') }}
          </IonButton>
          <IonButton expand="block" fill="clear" :disabled="acting" @click="reschedule">{{ t('job.reschedule') }}</IonButton>
          <IonButton expand="block" fill="clear" color="danger" :disabled="acting" data-testid="phone-job-cancel" @click="cancel">{{ t('job.cancel') }}</IonButton>
        </div>
        <div v-else-if="job.status === 'failed' || job.status === 'cancelled'" class="primary-action">
          <IonButton expand="block" :disabled="acting" data-testid="phone-job-retry" @click="retry">{{ t('job.retry') }}</IonButton>
        </div>
      </template>
      <p v-else-if="current.can('operator')" class="group-footer top">{{ t('job.notGranted') }}</p>

      <IonListHeader class="group-title">{{ t('job.content') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem v-if="job.snapshot.cover || job.snapshot.images.length" lines="full">
          <div class="media">
            <img v-if="job.snapshot.cover" :src="assetUrl(current.id, job.snapshot.cover.asset_id)" :alt="t('job.cover')" />
            <img v-for="img in job.snapshot.images" :key="img.asset_id" :src="assetUrl(current.id, img.asset_id)" :alt="img.name" />
          </div>
        </IonItem>
        <IonItem lines="full">
          <IonLabel class="ion-text-wrap post">{{ job.snapshot.post_text }}</IonLabel>
        </IonItem>
        <IonItem button @click="copy(job.snapshot.post_text)">
          <IonLabel color="primary">{{ t('job.copy') }}</IonLabel>
        </IonItem>
        <IonItem v-if="job.work_id" :router-link="`/works/${job.work_id}`" detail>
          <IonLabel>{{ t('job.openWork') }}</IonLabel>
        </IonItem>
      </IonList>

      <template v-if="job.attempts_detail.length">
        <IonListHeader class="group-title">{{ t('job.attempts') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="a in [...job.attempts_detail].reverse()" :key="a.attempt_no">
            <IonLabel class="ion-text-wrap">
              {{ t('job.attempt', { n: a.attempt_no }) }} · {{ outcome(a.outcome) }}
              <span class="detail-line">{{ a.message }}</span>
              <span class="detail-line">{{ time.at(a.started_at) }}<template v-if="a.runner_name"> · {{ a.runner_name }}</template></span>
            </IonLabel>
          </IonItem>
        </IonList>
      </template>
    </template>
  </Page>
</template>

<style scoped>
.head {
  padding: 16px 20px 12px;
}

.head h2 {
  margin: 0 0 4px;
  font-size: 22px;
  font-weight: 700;
}

.head p {
  margin: 8px 0 0;
  font-size: 15px;
  line-height: 1.45;
}

.primary-action {
  display: grid;
  gap: 4px;
}

.top {
  margin-top: 0;
}

.media {
  display: flex;
  gap: 6px;
  padding: 10px 0;
  overflow-x: auto;
}

.media img {
  width: 84px;
  height: 84px;
  border-radius: 8px;
  object-fit: cover;
}

.post {
  white-space: pre-wrap;
  font-size: 15px;
}
</style>
