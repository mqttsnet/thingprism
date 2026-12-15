<script setup lang="ts">
import {
  IonButton,
  IonButtons,
  IonCheckbox,
  IonContent,
  IonFooter,
  IonHeader,
  IonInput,
  IonItem,
  IonLabel,
  IonList,
  IonListHeader,
  IonNote,
  IonSegment,
  IonSegmentButton,
  IonSpinner,
  IonTitle,
  IonToggle,
  IonToolbar,
  useIonRouter,
} from '@ionic/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useAccounts, type Account } from '@/features/accounts/api'
import type { WorkDetail } from '@/features/library/api'
import { checkPublish, publish, useRefreshJobs, type Confirmation, type Job, type PublishMode } from '@/features/publishing/api'
import { createVariants, platformById, usePlatforms } from '@/features/variants/api'
import { ApiError } from '@/shared/api/client'
import { randomId } from '@/shared/lib/ids'

import { failed, toast } from '../lib/feedback'
import { useCurrentWorkspace } from '../workspace'

/**
 * Publish a work from the phone: pick its platform versions (or make one for a platform you have
 * an account on), the accounts granted to you, semi-automatic or automatic, now or at a time, and
 * confirm the compliance reminders the server lists. What is sent is frozen when the jobs are made.
 */
const props = defineProps<{ work: WorkDetail; preselect: string[] }>()
const emit = defineEmits<{ close: []; published: [Job[]]; changed: [] }>()
const { t } = useI18n()
const ionRouter = useIonRouter()
const current = useCurrentWorkspace()
const refreshJobs = useRefreshJobs()
const platforms = usePlatforms(() => current.id)
const accounts = useAccounts(() => current.id, { usable: true })

const variants = computed(() => props.work.documents.filter((d) => d.kind === 'variant'))
const chosen = ref<string[]>(props.preselect.length ? [...props.preselect] : variants.value.filter((v) => !v.errors).map((v) => v.id))
const picks = ref<Record<string, string[]>>({})
const mode = ref<PublishMode>('semi')
const timing = ref<'now' | 'later'>('now')
const startLocal = ref(localInput(new Date(Date.now() + 3600_000)))
const confirmations = ref<Confirmation[]>([])
const acknowledged = ref(false)
const sending = ref(false)
const making = ref<string | null>(null)
let key = randomId()

function localInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const platformName = (id: string | null | undefined) => platformById(platforms.data.value, id)?.name ?? id ?? ''
const official = (id: string | null | undefined) => platformById(platforms.data.value, id)?.channel === 'official'
const accountsFor = (platform: string | null | undefined): Account[] =>
  (accounts.data.value ?? []).filter((a) => a.platform === platform && a.status !== 'disabled')

/** Platforms you have an account on but this work has no version for yet. */
const missing = computed(() => {
  const have = new Set(variants.value.map((v) => v.platform))
  return [...new Set((accounts.data.value ?? []).map((a) => a.platform))].filter((p) => !have.has(p))
})

const selected = computed(() => variants.value.filter((v) => chosen.value.includes(v.id)))
const semiPossible = computed(() => selected.value.some((v) => !official(v.platform)))
const effectiveMode = computed<PublishMode>(() => (semiPossible.value ? mode.value : 'auto'))
const unavailable = (platform: string | null | undefined) => effectiveMode.value === 'semi' && official(platform)
const blocked = computed(() => selected.value.filter((v) => v.errors > 0))

// One account on a platform is the obvious choice.
watch(
  [selected, () => accounts.data.value],
  () => {
    for (const v of selected.value) {
      if (picks.value[v.id]) continue
      const list = accountsFor(v.platform)
      picks.value = { ...picks.value, [v.id]: list.length === 1 ? [list[0]!.id] : [] }
    }
  },
  { immediate: true },
)

const items = computed(() =>
  selected.value
    .filter((v) => !unavailable(v.platform))
    .map((v) => ({ variant_id: v.id, account_ids: picks.value[v.id] ?? [] }))
    .filter((item) => item.account_ids.length),
)
const count = computed(() => items.value.reduce((n, item) => n + item.account_ids.length, 0))

// A changed form is a new request; the same form sent again is the same request.
watch([chosen, picks, mode, timing, startLocal, acknowledged], () => (key = randomId()), { deep: true })

let checking = 0
watch(
  items,
  async (list) => {
    const run = ++checking
    acknowledged.value = false
    if (!list.length) {
      confirmations.value = []
      return
    }
    try {
      const found = await checkPublish(current.id, { items: list })
      if (run === checking) confirmations.value = found.confirmations
    } catch {
      if (run === checking) confirmations.value = []
    }
  },
  { deep: true, immediate: true },
)

const startAt = computed(() => (timing.value === 'later' && startLocal.value ? new Date(startLocal.value) : null))
const pastStart = computed(() => timing.value === 'later' && (!startAt.value || startAt.value.getTime() < Date.now()))
const canSend = computed(
  () => count.value > 0 && !blocked.value.length && !pastStart.value && (!confirmations.value.length || acknowledged.value),
)

function toggleVariant(id: string, on: boolean) {
  chosen.value = on ? [...new Set([...chosen.value, id])] : chosen.value.filter((v) => v !== id)
}

function toggleAccount(variantId: string, accountId: string, on: boolean) {
  const set = new Set(picks.value[variantId] ?? [])
  if (on) set.add(accountId)
  else set.delete(accountId)
  picks.value = { ...picks.value, [variantId]: [...set] }
}

function warning(a: Account): string {
  if (a.status === 'logged_out') return t('publish.loggedOut')
  if (a.status === 'needs_verification') return t('publish.verify')
  if (a.paused) return t('publish.paused')
  if (!a.official && !a.environment.runner_online) return t('publish.offline')
  return ''
}

async function makeVariant(platform: string) {
  making.value = platform
  try {
    const work = await createVariants(current.id, props.work.id, [platform])
    const made = work.documents.find((d) => d.kind === 'variant' && d.platform === platform)
    if (made) chosen.value = [...chosen.value, made.id]
    emit('changed')
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    making.value = null
  }
}

function fix(documentId: string) {
  emit('close')
  ionRouter.push(`/works/${props.work.id}/edit?doc=${documentId}`)
}

async function send() {
  sending.value = true
  try {
    const result = await publish(current.id, {
      request_key: key,
      items: items.value,
      start_at: startAt.value ? startAt.value.toISOString() : null,
      interval_minutes: 0,
      mode: effectiveMode.value,
      confirmed: acknowledged.value ? [...new Set(confirmations.value.map((c) => c.code))] : [],
    })
    await toast(effectiveMode.value === 'semi' ? t('publish.sentSemi', { count: result.jobs.length }) : t('publish.sent', { count: result.jobs.length }), 'success')
    await refreshJobs()
    emit('published', result.jobs)
  } catch (error) {
    if (error instanceof ApiError && error.code === 'needs_confirmation') {
      confirmations.value = (error.details as { confirmations?: Confirmation[] } | undefined)?.confirmations ?? []
      acknowledged.value = false
    }
    await failed(error, t('publish.failed'))
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <IonHeader>
    <IonToolbar>
      <IonButtons slot="start">
        <IonButton @click="emit('close')">{{ t('common.cancel') }}</IonButton>
      </IonButtons>
      <IonTitle>{{ t('publish.title') }}</IonTitle>
    </IonToolbar>
  </IonHeader>
  <IonContent class="grouped">
    <IonListHeader class="group-title first">{{ t('publish.what') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem v-for="v in variants" :key="v.id">
        <IonCheckbox
          :checked="chosen.includes(v.id)"
          justify="space-between"
          :data-testid="`phone-publish-variant-${v.platform}`"
          @ion-change="toggleVariant(v.id, $event.detail.checked)"
        >
          <IonLabel>
            {{ platformName(v.platform) }}
            <span class="detail-line">{{ v.title || t('common.untitled') }}</span>
          </IonLabel>
        </IonCheckbox>
      </IonItem>
      <IonItem v-for="p in missing" :key="p" button :disabled="making !== null" @click="makeVariant(p)">
        <IonLabel color="primary">{{ t('publish.make', { platform: platformName(p) }) }}</IonLabel>
        <IonSpinner v-if="making === p" slot="end" name="crescent" />
      </IonItem>
      <IonItem v-if="!variants.length && !missing.length" lines="none">
        <IonLabel class="muted ion-text-wrap">{{ t('publish.noAccounts') }}</IonLabel>
      </IonItem>
    </IonList>
    <p class="group-footer">{{ t('publish.whatHint') }}</p>

    <template v-for="v in blocked" :key="`blocked-${v.id}`">
      <IonList inset class="list-inset warning-list">
        <IonItem lines="none">
          <IonLabel class="ion-text-wrap">
            {{ t('publish.blocked', { platform: platformName(v.platform), count: v.errors }) }}
          </IonLabel>
          <IonButton slot="end" fill="clear" @click="fix(v.id)">{{ t('publish.fix') }}</IonButton>
        </IonItem>
      </IonList>
    </template>

    <template v-for="v in selected" :key="`accounts-${v.id}`">
      <IonListHeader class="group-title">{{ t('publish.accounts', { platform: platformName(v.platform) }) }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem v-if="unavailable(v.platform)" lines="none">
          <IonLabel class="muted ion-text-wrap">{{ t('publish.officialSemi') }}</IonLabel>
        </IonItem>
        <template v-else>
          <IonItem v-for="a in accountsFor(v.platform)" :key="a.id">
            <IonCheckbox
              :checked="(picks[v.id] ?? []).includes(a.id)"
              justify="space-between"
              @ion-change="toggleAccount(v.id, a.id, $event.detail.checked)"
            >
              <IonLabel>
                {{ a.name }}
                <span v-if="warning(a)" class="detail-line warn">{{ warning(a) }}</span>
              </IonLabel>
            </IonCheckbox>
          </IonItem>
          <IonItem v-if="!accountsFor(v.platform).length" lines="none">
            <IonLabel class="muted">{{ t('publish.noAccount') }}</IonLabel>
          </IonItem>
        </template>
      </IonList>
    </template>

    <template v-if="selected.length">
      <IonListHeader class="group-title">{{ t('publish.how') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem v-if="semiPossible">
          <IonSegment :value="mode" @ion-change="mode = $event.detail.value as PublishMode">
            <IonSegmentButton value="semi"><IonLabel>{{ t('publish.semi') }}</IonLabel></IonSegmentButton>
            <IonSegmentButton value="auto"><IonLabel>{{ t('publish.auto') }}</IonLabel></IonSegmentButton>
          </IonSegment>
        </IonItem>
        <IonItem>
          <IonSegment :value="timing" @ion-change="timing = $event.detail.value as 'now' | 'later'">
            <IonSegmentButton value="now"><IonLabel>{{ t('publish.now') }}</IonLabel></IonSegmentButton>
            <IonSegmentButton value="later"><IonLabel>{{ t('publish.later') }}</IonLabel></IonSegmentButton>
          </IonSegment>
        </IonItem>
        <IonItem v-if="timing === 'later'">
          <IonInput v-model="startLocal" type="datetime-local" :label="t('publish.at')" />
        </IonItem>
      </IonList>
      <p class="group-footer">{{ effectiveMode === 'semi' ? t('publish.semiHint') : t('publish.autoHint') }}</p>
      <p v-if="pastStart" class="group-footer warn">{{ t('publish.past') }}</p>
    </template>

    <template v-if="confirmations.length">
      <IonListHeader class="group-title">{{ t('publish.check') }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem v-for="c in confirmations" :key="`${c.variant_id}-${c.code}`">
          <IonLabel class="ion-text-wrap">
            {{ c.message }}
            <span class="detail-line">{{ platformName(c.platform) }} · {{ c.title }}</span>
          </IonLabel>
        </IonItem>
        <IonItem lines="none">
          <IonToggle v-model="acknowledged" justify="space-between" data-testid="phone-publish-ack">{{ t('publish.checked') }}</IonToggle>
        </IonItem>
      </IonList>
    </template>
    <div class="spacer" />
  </IonContent>
  <IonFooter :translucent="true">
    <IonToolbar>
      <div class="send">
        <IonButton expand="block" :disabled="!canSend || sending" data-testid="phone-publish-send" @click="send">
          <IonSpinner v-if="sending" name="crescent" />
          <template v-else>{{ count ? t('publish.send', { count }) : t('publish.pick') }}</template>
        </IonButton>
        <IonNote v-if="effectiveMode === 'semi' && count" class="note">{{ t('publish.semiNote') }}</IonNote>
      </div>
    </IonToolbar>
  </IonFooter>
</template>

<style scoped>
.first {
  margin-top: 16px;
}

.warn {
  color: var(--ion-color-warning-shade);
}

.warning-list {
  --background: color-mix(in srgb, var(--ion-color-danger) 10%, var(--tp-cell));
}

.send {
  display: grid;
  gap: 4px;
  padding: 6px 16px;
}

.send ion-button {
  --border-radius: 12px;
  min-height: 48px;
  font-size: 17px;
  font-weight: 600;
}

.note {
  font-size: 12px;
  text-align: center;
}

.spacer {
  height: 24px;
}
</style>
