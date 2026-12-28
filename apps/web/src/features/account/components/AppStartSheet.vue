<script setup lang="ts">
import { ref, watch } from 'vue'

import { useSession } from '@/app/auth/session'
import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSecurityApi } from '../api'
import OwnPassword from './OwnPassword.vue'

/** The app shall open without a question: only the person themselves may say so. */
const open = defineModel<boolean>('open', { required: true })
const api = useSecurityApi()
const session = useSession()
const password = ref('')
const refused = ref<string | null>(null)
const busy = ref(false)
watch(open, () => (password.value = ''))
watch(password, () => (refused.value = null))

async function save() {
  if (!password.value) return
  busy.value = true
  try {
    await api.askAtStart(false, password.value)
    await session.load()
    open.value = false
  } catch (error) {
    refused.value = error instanceof ApiError ? errorText(error, t('common.failed')) : t('common.failed')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('account.appStart.stop')" :description="t('account.appStart.stopHint')">
    <form id="tp-app-start" @submit.prevent="save">
      <OwnPassword v-model="password" :label="t('account.password.current')" :error="refused" />
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-app-start" :loading="busy" :disabled="!password">{{ t('account.appStart.stopYes') }}</UiButton>
    </template>
  </Sheet>
</template>
