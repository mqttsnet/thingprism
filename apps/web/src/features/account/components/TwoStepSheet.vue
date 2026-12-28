<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { useSession } from '@/app/auth/session'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import QrCode from '@/shared/ui/QrCode.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSecurityApi, type AuthenticatorSetup } from '../api'
import RecoveryCodes from './RecoveryCodes.vue'

/**
 * Two-step verification: turn it on (password, scan, codes), get new recovery codes, or turn it off.
 * Each begins with the password, so that it is really the owner who does it.
 */
export type TwoStepTask = 'enable' | 'codes' | 'disable'
const task = defineModel<TwoStepTask | null>('task', { required: true })
const api = useSecurityApi()
const session = useSession()

const step = ref<'password' | 'scan' | 'codes'>('password')
const password = ref('')
const code = ref('')
const setup = ref<AuthenticatorSetup | null>(null)
const codes = ref<string[]>([])
const busy = ref(false)
const refused = ref('')

/** Keeps its words while the sheet leaves. */
const shown = ref<TwoStepTask>('enable')
/** What changes a second step that is on asks for it as well: the password alone would be one step. */
const isOn = computed(() => shown.value !== 'enable')
const open = computed({ get: () => task.value !== null, set: (is) => is || close() })
watch(task, (next) => {
  if (!next) return
  shown.value = next
  step.value = 'password'
  password.value = code.value = refused.value = ''
  setup.value = null
  codes.value = []
})

function close() {
  // Whether the account has a second step is part of who is signed in.
  if (codes.value.length) void session.load()
  task.value = null
}

const ACTIONS: Record<TwoStepTask, () => Promise<unknown>> = {
  enable: async () => {
    setup.value = await api.beginTwoStep(password.value)
    step.value = 'scan'
  },
  codes: async () => {
    codes.value = (await api.newRecoveryCodes(password.value, code.value.trim())).codes
    step.value = 'codes'
  },
  disable: async () => {
    await api.endTwoStep(password.value, code.value.trim())
    await session.load()
    task.value = null
    toastDone(t('account.twoStep.turnedOff'))
  },
}
async function confirmSetup() {
  codes.value = (await api.confirmTwoStep(code.value.trim())).codes
  step.value = 'codes'
}

async function next() {
  busy.value = true
  refused.value = ''
  try {
    await (step.value === 'scan' ? confirmSetup() : ACTIONS[shown.value]())
  } catch (error) {
    refused.value = errorText(error, t('common.failed'))
  } finally {
    busy.value = false
  }
}

const ready = computed(() => (step.value === 'scan' ? !!code.value.trim() : !!password.value && (!isOn.value || !!code.value.trim())))
const action = computed(() => {
  if (step.value === 'scan') return t('account.twoStep.turnOn')
  return t(shown.value === 'disable' ? 'account.twoStep.turnOff' : 'account.twoStep.goOn')
})
const description = computed(() => {
  if (step.value === 'codes') return t(shown.value === 'enable' ? 'account.twoStep.isOn' : 'account.codes.renewed')
  return step.value === 'scan' ? t('account.twoStep.scanHint') : t(`account.twoStep.before.${shown.value}`)
})
</script>

<template>
  <Sheet v-model:open="open" :title="t(`account.twoStep.title.${shown}`)" :description="description" :locked="step === 'codes'">
    <RecoveryCodes v-if="step === 'codes'" :codes="codes" />
    <form v-else id="tp-two-step" @submit.prevent="next">
      <TextField
        v-if="step === 'password'"
        v-model="password"
        type="password"
        :label="t('account.password.current')"
        autocomplete="current-password"
        reveal
        autofocus
      />
      <template v-else-if="setup">
        <div class="scan"><QrCode :value="setup.uri" :label="t('account.twoStep.qr')" data-testid="totp-qr" /></div>
        <p class="tp-sub secret">{{ t('account.twoStep.byHand') }} <code data-testid="totp-secret">{{ setup.secret }}</code></p>
      </template>
      <TextField
        v-if="step === 'scan' || isOn"
        v-model="code"
        :label="t(isOn ? 'account.twoStep.eitherCode' : 'auth.code')"
        :placeholder="t('auth.sixDigits')"
        autocomplete="one-time-code"
        :inputmode="isOn ? 'text' : 'numeric'"
      />
      <AuthNote v-if="refused">{{ refused }}</AuthNote>
    </form>
    <template #footer>
      <UiButton v-if="step === 'codes'" kind="primary" wide @click="close">{{ t('account.codes.kept') }}</UiButton>
      <UiButton v-else kind="primary" wide type="submit" form="tp-two-step" :loading="busy" :disabled="!ready">{{ action }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.scan {
  margin-top: 16px;
  text-align: center;
}

.secret {
  margin-top: 10px;
  text-align: center;
}

code {
  overflow-wrap: anywhere;
  color: var(--tp-text);
  font-family: var(--tp-mono);
  user-select: all;
}
</style>
