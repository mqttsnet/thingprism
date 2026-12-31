<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'

import { hostOf } from '@/features/devices/links'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import { choose, confirm } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useSync, useSyncApi, type SyncComputer } from '../api'
import InviteSheet from '../components/InviteSheet.vue'
import OpenQuestions from '../components/OpenQuestions.vue'
import PasswordSheet, { type Asked } from '../components/PasswordSheet.vue'
import RecoverySheet from '../components/RecoverySheet.vue'
import StartSheet from '../components/StartSheet.vue'
import VaultPart from '../components/VaultPart.vue'
import { isSyncLink, pageOf } from '../entry'

/** 同步: this list on several computers of one person, by way of a server that cannot read it. */
const query = useSync()
const api = useSyncApi()
const now = useNow()

const sync = computed(() => query.data.value)
const state = computed(() => sync.value?.state ?? 'off')
const running = computed(() => state.value === 'on')
const meeting = computed(() => sync.value?.meeting)
const alone = computed(() => running.value && sync.value?.computers?.length === 1)

/* ---------------------------------------------------------------- beginning */

const typed = ref('')
const unclear = ref<string | null>(null)
const visited = ref<string | null>(null)
/** The system opened the app with a link, or somebody pasted one. */
const link = useQueryParam('link')
const recoveryCode = ref<string | null>(null)

function next() {
  unclear.value = null
  if (isSyncLink(typed.value)) {
    link.value = typed.value.trim()
    return
  }
  const page = pageOf(typed.value)
  if (!page) unclear.value = t('sync.off.unclear')
  else {
    visited.value = page
    openExternal(page)
  }
}
function started(code: string | null) {
  typed.value = ''
  visited.value = null
  recoveryCode.value = code
}

const entered = ref('')
const working = ref(false)
async function work<T>(what: Promise<T>): Promise<T | undefined> {
  working.value = true
  const done = await attempt(what, t('common.failed'))
  working.value = false
  return done?.value
}
async function enterCode() {
  if (await work(api.enterCode(entered.value))) entered.value = ''
}
const notNow = () => work(api.stop(false))

/* ---------------------------------------------------------------- running */

const asks = computed(() => !!(sync.value?.questions?.length || sync.value?.conflicts?.length))
const line = computed(() => {
  const s = sync.value
  if (!s) return ''
  if (s.reason) return reasonText(s.reason)
  if (asks.value) return t('sync.state.asks')
  if (s.waiting) return t('sync.state.waiting')
  return [t('sync.state.good'), s.synced_at && sinceText(s.synced_at, now.value)].filter(Boolean).join(' · ')
})
/** It stopped for good, or the server may have shut this computer out: without HTTPS nobody can prove that to it. */
const needsLink = computed(() => state.value === 'stopped' || sync.value?.reason?.code === 'join_stranger')
const tone = computed(() => (state.value === 'stopped' ? 'error' : sync.value?.reason || asks.value ? 'warn' : sync.value?.waiting ? 'busy' : 'ok'))

const inviting = ref(false)
const asked = shallowRef<Asked | null>(null)

const wroteText = (computer: SyncComputer) => (computer.wrote_at ? t('sync.computers.wrote', { time: sinceText(computer.wrote_at, now.value) }) : t('sync.computers.never'))
async function remove(computer: SyncComputer) {
  const sure = await confirm({
    title: t('sync.computers.removeTitle', { name: computer.name }),
    description: t('sync.computers.removeText'),
    action: t('sync.computers.remove'),
  })
  if (sure && (await work(api.remove(computer.id)))) toastDone(t('sync.computers.removed', { name: computer.name }))
}
function switchSecrets(on: boolean) {
  asked.value = {
    title: t(on ? 'sync.secrets.on' : 'sync.secrets.off'),
    description: t('sync.secrets.hint'),
    action: t(on ? 'sync.secrets.switchOn' : 'sync.secrets.switchOff'),
    run: async (password) => void (await api.setSecrets(on, password)),
  }
}
function renewCode() {
  asked.value = {
    title: t('sync.recovery.renewTitle'),
    description: t('sync.recovery.renewText'),
    action: t('sync.recovery.renew'),
    run: async (password) => {
      recoveryCode.value = await api.newRecoveryCode(password)
    },
  }
}
async function stop() {
  let erase = false
  if (alone.value) {
    const way = await choose({
      title: t('sync.stop.question'),
      description: t('sync.stop.last'),
      options: [
        { value: 'keep', icon: 'cloud', label: t('sync.stop.keep'), hint: t('sync.stop.keepHint') },
        { value: 'erase', icon: 'trash', label: t('sync.stop.erase'), hint: t('sync.stop.eraseHint') },
      ],
    })
    if (way === null) return
    erase = way === 'erase'
  } else if (!(await confirm({ title: t('sync.stop.question'), description: t('sync.stop.hint'), action: t('sync.stop.action') }))) return
  const told = await work(api.stop(erase))
  if (told !== undefined) toastDone(t(told ? 'sync.stop.done' : 'sync.stop.untold'))
}
</script>

<template>
  <div class="page">
    <p v-if="query.notOwner.value" class="tp-sub">{{ t('sync.notOwner') }}</p>
    <VaultPart v-else-if="query.isServer.value" />
    <AsyncState v-else :query="query" :what="t('sync.title')">
      <template v-if="sync">
        <form v-if="state === 'off'" class="off" @submit.prevent="next">
          <p class="tp-sub">{{ t('sync.off.what') }}</p>
          <p class="tp-sub">{{ t('sync.off.locked') }}</p>
          <TextField v-model="typed" :label="t('sync.off.field')" placeholder="sync.example.com" :error="unclear" mono data-testid="sync-entry" />
          <Banner v-if="visited" icon="globe">
            {{ t('sync.off.inBrowser') }}
            <template #action><UiButton kind="link" @click="openExternal(visited)">{{ t('sync.off.again') }}</UiButton></template>
          </Banner>
          <UiButton kind="primary" type="submit" :disabled="!typed.trim()">{{ t('sync.off.next') }}</UiButton>
        </form>

        <form v-else-if="state === 'code'" class="off" @submit.prevent="enterCode">
          <h2 class="tp-heading">{{ t('sync.code.title') }}</h2>
          <p class="tp-sub">{{ t('sync.code.hint') }}</p>
          <TextField v-model="entered" :label="t('sync.code.field')" placeholder="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX" mono autocomplete="off" data-testid="recovery-entry" />
          <div class="tp-row">
            <UiButton kind="primary" type="submit" :loading="working" :disabled="!entered.trim()">{{ t('sync.code.open') }}</UiButton>
            <UiButton :disabled="working" @click="notNow">{{ t('sync.meeting.no') }}</UiButton>
          </div>
        </form>

        <div v-else-if="state === 'choose' && meeting" class="off" data-testid="sync-meeting">
          <h2 class="tp-heading">{{ t('sync.meeting.title', { count: meeting.here + meeting.there - meeting.both }) }}</h2>
          <p class="tp-sub">{{ meeting.both ? t('sync.meeting.both', { count: meeting.both }) : t('sync.meeting.none') }}</p>
          <p v-if="meeting.here" class="tp-sub">{{ t('sync.meeting.keeps') }}</p>
          <div class="tp-row">
            <UiButton kind="primary" :loading="working" @click="work(api.begin())">{{ t('sync.meeting.yes') }}</UiButton>
            <UiButton :disabled="working" @click="notNow">{{ t('sync.meeting.no') }}</UiButton>
          </div>
        </div>

        <template v-else>
          <SettingRow icon="cloud" :title="hostOf(sync.server ?? '')" data-testid="sync-state">
            <template #description><StatusDot :tone="tone" /> {{ line }}</template>
            <UiButton v-if="running && sync.reason" size="s" :loading="working" @click="work(api.now())">{{ t('sync.state.retry') }}</UiButton>
          </SettingRow>
          <form v-if="needsLink" class="again" @submit.prevent="next">
            <TextField v-model="typed" :label="t('sync.state.newLink')" placeholder="https://…/connect#sync/…" :error="unclear" mono data-testid="sync-entry" />
            <UiButton type="submit" :disabled="!typed.trim()">{{ t('sync.off.next') }}</UiButton>
          </form>
          <Banner v-if="alone && !sync.recovery_saved && recoveryCode === null" icon="warn" class="banner">
            {{ t('sync.recovery.notSaved') }}
            <template #action><UiButton @click="renewCode">{{ t('sync.recovery.renew') }}</UiButton></template>
          </Banner>

          <template v-if="running">
            <OpenQuestions :questions="sync.questions ?? []" :conflicts="sync.conflicts ?? []" />
            <DrawerSection :title="t('sync.computers.title')" class="computers">
              <template #action><UiButton kind="link" icon="plus" @click="inviting = true">{{ t('sync.computers.add') }}</UiButton></template>
              <SettingRow
                v-for="computer in sync.computers"
                :key="computer.id"
                icon="pc"
                :title="computer.name"
                :description="computer.is_this ? t('sync.computers.here') : wroteText(computer)"
                data-testid="sync-computer"
              >
                <UiButton v-if="!computer.is_this" size="s" @click="remove(computer)">{{ t('sync.computers.remove') }}</UiButton>
              </SettingRow>
            </DrawerSection>
            <SettingRow icon="key" :title="t('sync.secrets.title')" :description="t('sync.secrets.hint')">
              <UiSwitch :model-value="!!sync.secrets" :label="t('sync.secrets.title')" @update:model-value="switchSecrets" />
            </SettingRow>
            <SettingRow icon="lock" :title="t('sync.recovery.name')" :description="t('sync.recovery.row')">
              <UiButton @click="renewCode">{{ t('sync.recovery.renew') }}</UiButton>
            </SettingRow>
          </template>
          <SettingRow icon="cloudoff" :title="t('sync.stop.title')" :description="t('sync.stop.hint')">
            <UiButton @click="stop">{{ t('sync.stop.action') }}</UiButton>
          </SettingRow>
        </template>

        <DrawerSection v-if="sync.also_keeps" :title="t('sync.vault.title')" class="vault"><VaultPart /></DrawerSection>
      </template>
    </AsyncState>
    <StartSheet :link="link" @closed="link = null" @started="started" />
    <RecoverySheet v-model:code="recoveryCode" />
    <InviteSheet v-model:open="inviting" />
    <PasswordSheet v-model:asked="asked" />
  </div>
</template>

<style scoped>
.page {
  max-width: 640px;
}

.off {
  display: grid;
  gap: 14px;
  justify-items: start;
}

.off > p {
  line-height: 1.65;
}

.off > :deep(.field),
.off > :deep(.banner) {
  width: 100%;
}

.again {
  display: flex;
  align-items: end;
  gap: 10px;
  margin: 12px 0 18px;
}

.again > :first-child {
  flex: 1;
}

.banner {
  margin: 12px 0 18px;
}

.computers {
  margin-top: 22px;
}

.vault {
  margin-top: 34px;
}
</style>
