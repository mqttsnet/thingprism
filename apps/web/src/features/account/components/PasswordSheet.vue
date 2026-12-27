<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSecurityApi } from '../api'

/** Another password for oneself. Every other device is signed out with it. */
const LEAST = 10
const open = defineModel<boolean>('open', { required: true })
const api = useSecurityApi()

const form = reactive({ current: '', next: '', repeat: '' })
const busy = ref(false)
const refused = ref('')

const problem = computed(() => {
  if (form.next && form.next.length < LEAST) return t('account.password.tooShort', { count: LEAST })
  return form.repeat && form.repeat !== form.next ? t('account.password.different') : ''
})
const ready = computed(() => !!form.current && !!form.next && !!form.repeat && !problem.value)

watch(open, (is) => is && Object.assign(form, { current: '', next: '', repeat: '' }))
// The server's answer is about what was sent; editing a field starts over.
watch(form, () => (refused.value = ''))

async function change() {
  if (!ready.value) return
  busy.value = true
  try {
    await api.changePassword(form.current, form.next)
    open.value = false
    toastDone(t('account.password.changed'))
  } catch (error) {
    refused.value = errorText(error, t('common.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('me.password')" :description="t('account.password.hint')">
    <form id="tp-password" @submit.prevent="change">
      <TextField v-model="form.current" type="password" :label="t('account.password.current')" autocomplete="current-password" reveal autofocus />
      <TextField v-model="form.next" type="password" :label="t('account.password.next')" autocomplete="new-password" reveal />
      <TextField v-model="form.repeat" type="password" :label="t('account.password.repeat')" autocomplete="new-password" reveal />
      <AuthNote v-if="refused || problem">{{ refused || problem }}</AuthNote>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-password" :loading="busy" :disabled="!ready">{{ t('me.password') }}</UiButton>
    </template>
  </Sheet>
</template>
