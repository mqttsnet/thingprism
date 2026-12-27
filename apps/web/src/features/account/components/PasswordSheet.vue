<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { useSession } from '@/app/auth/session'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSecurityApi } from '../api'

/**
 * Another password for oneself; every other device is signed out with it. Or the first one, with the address to
 * sign in with: on one's own computer nobody was asked for either.
 */
const LEAST = 10
const open = defineModel<boolean>('open', { required: true })
const api = useSecurityApi()
const session = useSession()
const first = computed(() => session.user?.has_password === false)

const form = reactive({ email: '', current: '', next: '', repeat: '' })
const busy = ref(false)
const refused = ref('')

const problem = computed(() => {
  if (form.next && form.next.length < LEAST) return t('account.password.tooShort', { count: LEAST })
  return form.repeat && form.repeat !== form.next ? t('account.password.different') : ''
})
const ready = computed(() => !!(first.value ? form.email.trim() : form.current) && !!form.next && !!form.repeat && !problem.value)

watch(open, (is) => is && Object.assign(form, { email: '', current: '', next: '', repeat: '' }))
// The server's answer is about what was sent; editing a field starts over.
watch(form, () => (refused.value = ''))

async function change() {
  if (!ready.value) return
  busy.value = true
  try {
    const isFirst = first.value
    await (isFirst ? api.firstPassword(form.email.trim(), form.next) : api.changePassword(form.current, form.next))
    if (isFirst) await session.load()
    open.value = false
    toastDone(t(isFirst ? 'account.password.firstDone' : 'account.password.changed'))
  } catch (error) {
    refused.value = errorText(error, t('common.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="t(first ? 'account.password.first' : 'me.password')" :description="t(first ? 'account.password.firstHint' : 'account.password.hint')">
    <form id="tp-password" @submit.prevent="change">
      <TextField v-if="first" v-model="form.email" :label="t('account.password.email')" autocomplete="username" autofocus />
      <TextField v-else v-model="form.current" type="password" :label="t('account.password.current')" autocomplete="current-password" reveal autofocus />
      <TextField v-model="form.next" type="password" :label="t('account.password.next')" autocomplete="new-password" reveal />
      <TextField v-model="form.repeat" type="password" :label="t('account.password.repeat')" autocomplete="new-password" reveal />
      <AuthNote v-if="refused || problem">{{ refused || problem }}</AuthNote>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-password" :loading="busy" :disabled="!ready">{{ t(first ? 'account.password.first' : 'me.password') }}</UiButton>
    </template>
  </Sheet>
</template>
