<script setup lang="ts">
import { ref } from 'vue'

import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import AuthLayout from './AuthLayout.vue'
import AuthNote from './AuthNote.vue'
import { useSession } from './session'

/** After the password (or Google, GitHub): the code of the authenticator, or a recovery code. */
const emit = defineEmits<{ done: []; /** Back to the password, and what to say there. */ back: [message: string] }>()
const session = useSession()

const code = ref('')
const recovery = ref(false)
const busy = ref(false)
const error = ref('')

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await session.finishLogin(code.value.trim())
    emit('done')
  } catch (e) {
    const text = errorText(e, t('auth.codeFailed'))
    if (e instanceof ApiError && e.code === 'mfa_expired') emit('back', text)
    error.value = text
    code.value = ''
  } finally {
    busy.value = false
  }
}

function change() {
  recovery.value = !recovery.value
  code.value = ''
  error.value = ''
}
</script>

<template>
  <AuthLayout :title="t('auth.twoStep')" :subtitle="t(recovery ? 'auth.recoveryHint' : 'auth.codeHint')">
    <form @submit.prevent="submit">
      <TextField
        :key="String(recovery)"
        v-model="code"
        :label="t(recovery ? 'auth.recoveryCode' : 'auth.code')"
        :placeholder="recovery ? 'xxxx-xxxx-xxxx-xxxx' : t('auth.sixDigits')"
        :name="recovery ? 'recovery-code' : 'one-time-code'"
        :autocomplete="recovery ? 'off' : 'one-time-code'"
        :inputmode="recovery ? 'text' : 'numeric'"
        :maxlength="recovery ? 40 : 7"
        autocapitalize="off"
        autofocus
      />
      <AuthNote v-if="error">{{ error }}</AuthNote>
      <UiButton kind="primary" type="submit" wide class="submit" :loading="busy" :disabled="!code.trim()">{{ t('auth.verify') }}</UiButton>
    </form>
    <p class="links">
      <UiButton kind="link" @click="change">{{ t(recovery ? 'auth.useAuthenticator' : 'auth.useRecovery') }}</UiButton>
      <UiButton kind="link" @click="emit('back', '')">{{ t('auth.startAgain') }}</UiButton>
    </p>
    <p class="tp-sub lost">{{ t('auth.lostBoth') }}</p>
  </AuthLayout>
</template>

<style scoped>
.submit {
  margin-top: 20px;
}

.links {
  display: flex;
  justify-content: center;
  gap: 20px;
  margin-top: 16px;
}

.lost {
  margin-top: 10px;
  text-align: center;
}
</style>
