<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import OwnPassword from '@/features/account/components/OwnPassword.vue'
import { reportError } from '@/shared/api/attempt'
import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { saveFile } from '@/shared/lib/download'
import { formatBytes } from '@/shared/lib/format'
import { dateTimeText } from '@/shared/lib/time'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useBackupApi, type Backup } from '../api'

/** A backup leaves this installation only locked, and only by the person who owns it. */
const backup = defineModel<Backup | null>({ required: true })
const api = useBackupApi()

const LEAST = 8
const password = ref('')
const myPassword = ref('')
const error = ref<string | null>(null)
const myError = ref<string | null>(null)
const busy = ref(false)
const open = computed({ get: () => backup.value !== null, set: (is) => is || (backup.value = null) })
watch(open, () => {
  password.value = myPassword.value = ''
  error.value = myError.value = null
})
watch(password, () => (error.value = null))
watch(myPassword, () => (myError.value = null))

async function run() {
  const item = backup.value
  if (!item) return
  if (password.value.length < LEAST) {
    error.value = t('backups.downloadSheet.passwordHint', { least: LEAST })
    return
  }
  busy.value = true
  try {
    const file = await api.download(item.name, { my_password: myPassword.value, password: password.value })
    saveFile(item.name.replace(/\.tar\.gz$/, '.tpb'), file)
    backup.value = null
  } catch (failure) {
    if (failure instanceof ApiError && failure.code === 'wrong_password') myError.value = errorText(failure, t('common.failed'))
    else reportError(failure, t('common.failed'))
  }
  busy.value = false
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('backups.downloadSheet.title')"
    :description="backup ? t('backups.downloadSheet.description', { date: dateTimeText(backup.at), size: formatBytes(backup.size) }) : undefined"
  >
    <form id="backup-download" @submit.prevent="run">
      <TextField
        v-model="password"
        type="password"
        reveal
        maxlength="256"
        :label="t('backups.downloadSheet.password')"
        :hint="t('backups.downloadSheet.passwordHint', { least: LEAST })"
        :error="error"
        autocomplete="new-password"
        autofocus
      />
      <OwnPassword v-model="myPassword" class="field" :label="t('backups.myPassword')" :hint="t('backups.myPasswordHint')" :error="myError" />
      <p class="tp-sub field">{{ t('backups.downloadSheet.warning') }}</p>
    </form>
    <template #footer>
      <UiButton kind="primary" type="submit" form="backup-download" wide icon="down2" :loading="busy" :disabled="!password || !myPassword">
        {{ t('backups.downloadSheet.run') }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.field {
  margin-top: 14px;
}
</style>
