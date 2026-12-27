<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import OwnPassword from '@/features/account/components/OwnPassword.vue'
import PasswordField from '@/features/transfer/components/PasswordField.vue'
import { reportError } from '@/shared/api/attempt'
import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import Halo from '@/shared/ui/Halo.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useBackupApi, type BackupContents } from '../api'
import { untilBack } from '../restarting'

/** Putting a backup back: open it when it is locked, say what is in it and what happens, wait. */
const source = defineModel<{ name: string; locked: boolean } | null>({ required: true })
const api = useBackupApi()

type Step = 'locked' | 'reading' | 'ask' | 'restarting' | 'stayed'
const step = ref<Step>('reading')
const contents = ref<BackupContents | null>(null)
/** Who would run this server afterwards without doing so now: normal on a new computer, a warning otherwise. */
const strangers = computed(() => contents.value?.superadmins.filter((a) => !a.here) ?? [])
const names = (admins: readonly BackupContents['superadmins'][number][]) =>
  admins.map((a) => t('backups.restoreSheet.superadmin', { email: a.email, date: dateTimeText(a.since) })).join(t('backups.restoreSheet.comma'))
const password = ref('')
const myPassword = ref('')
const error = ref<string | null>(null)
const busy = ref(false)
const open = computed({ get: () => source.value !== null, set: (is) => is || (source.value = null) })

watch(source, (next) => {
  password.value = myPassword.value = ''
  error.value = null
  contents.value = null
  if (!next) return
  step.value = next.locked ? 'locked' : 'reading'
  if (!next.locked) void read(next.name)
})
watch([password, myPassword], () => (error.value = null))

async function read(name: string) {
  step.value = 'reading'
  try {
    contents.value = await api.look(name)
    step.value = 'ask'
  } catch (failure) {
    reportError(failure, t('common.failed'))
    source.value = null
  }
}

/** What is wrong with a password stands under it; anything else is said as usual. */
async function guarded(codes: string[], work: () => Promise<void>) {
  busy.value = true
  try {
    await work()
  } catch (failure) {
    if (failure instanceof ApiError && codes.includes(failure.code)) error.value = errorText(failure, t('common.failed'))
    else reportError(failure, t('common.failed'))
  }
  busy.value = false
}

const unlock = () =>
  guarded(['bundle_password_wrong'], async () => {
    const opened = await api.unlock(source.value!.name, password.value)
    await read(opened.name)
  })

const restore = () =>
  guarded(['wrong_password'], async () => {
    await api.restore(contents.value!.name, myPassword.value)
    step.value = 'restarting'
    if ((await untilBack()) === 'stayed') step.value = 'stayed'
    else window.location.reload()
  })
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="step === 'locked' || step === 'ask' ? t('backups.restoreSheet.title') : undefined"
    :label="t('backups.restoreSheet.title')"
    :locked="step === 'restarting'"
  >
    <Halo v-if="step === 'reading'" icon="box" state="running" :title="t('backups.restoreSheet.reading')" />
    <Halo
      v-else-if="step === 'restarting' || step === 'stayed'"
      :icon="step === 'stayed' ? 'warn' : 'refresh'"
      :state="step === 'stayed' ? 'bad' : 'running'"
      :title="t(`backups.restoreSheet.${step}`)"
      :description="t(`backups.restoreSheet.${step}Hint`)"
    />
    <form v-else-if="step === 'locked'" id="backup-restore" @submit.prevent="unlock">
      <PasswordField v-model="password" class="field" :label="t('backups.restoreSheet.locked')" :error="error" autofocus />
    </form>
    <form v-else-if="contents" id="backup-restore" @submit.prevent="restore">
      <dl class="field">
        <KeyValue :name="t('backups.restoreSheet.made')">{{ dateTimeText(contents.made_at) }}</KeyValue>
        <KeyValue :name="t('backups.restoreSheet.version')">ThingPrism {{ contents.version }}</KeyValue>
        <KeyValue :name="t('backups.restoreSheet.holds')">
          {{ t('backups.restoreSheet.counts', { accounts: contents.accounts, proxies: contents.proxies, users: contents.users }) }}
        </KeyValue>
        <KeyValue :name="t('backups.restoreSheet.superadmins')">{{ contents.superadmins.map((a) => a.email).join(t('backups.restoreSheet.comma')) }}</KeyValue>
      </dl>
      <p v-if="strangers.length" class="tp-warn field">{{ t('backups.restoreSheet.strangers', { who: names(strangers) }) }}</p>
      <div class="then">
        <b>{{ t('backups.restoreSheet.then') }}</b>
        <span class="tp-sub">{{ t('backups.restoreSheet.thenText') }}</span>
      </div>
      <OwnPassword v-model="myPassword" class="field" :label="t('backups.myPassword')" :hint="t('backups.myPasswordHint')" :error="error" />
    </form>
    <template v-if="step === 'locked' || step === 'ask'" #footer>
      <UiButton kind="primary" type="submit" form="backup-restore" wide :loading="busy" :disabled="step === 'locked' ? !password : !myPassword">
        {{ t(step === 'locked' ? 'backups.restoreSheet.unlock' : 'backups.restoreSheet.run') }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.field {
  margin-top: 14px;
}

.then {
  display: grid;
  gap: 3px;
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

b {
  font-weight: 600;
}
</style>
