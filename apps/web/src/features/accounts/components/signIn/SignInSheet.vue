<script setup lang="ts">
import { computed } from 'vue'

import { traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import Halo from '@/shared/ui/Halo.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSignInFlow } from '../../signInFlow'
import { useSignInSteps } from '../../useSignInSteps'
import { vendorName } from '../../vendors'
import OtpBox from '../OtpBox.vue'
import CodeStep from './CodeStep.vue'
import FormStep from './FormStep.vue'
import LinkStep from './LinkStep.vue'
import VendorStep from './VendorStep.vue'

/** Adding an account and signing in again. Mounted once in the frame (../../shell.ts). */
const flow = useSignInFlow()
const { step, vendor, provider, account, use, form, color, keyVendor, keyVendors, renewing, seatId, ready, choice, run, method, ...go } = useSignInSteps()

const open = computed({ get: () => flow.request !== null, set: (is) => is || flow.close() })
const signIn = computed(() => run.current.value)
const icon = computed(() => vendor.value?.icon ?? 'users')
const vendorText = computed(() => (vendor.value ? vendorName(vendor.value) : ''))

/** Steps with a large sign in the middle have their title there. */
const head = computed<{ title?: string; description?: string }>(() => {
  if (step.value === 'vendor') return { title: t('signIn.addTitle'), description: t('signIn.addHint') }
  if (step.value === 'link') return { title: t('signIn.link.title'), description: t('signIn.link.hint') }
  if (step.value !== 'form') return {}
  if (account.value && renewing.value) return { title: t('signIn.again', { name: account.value.name }) }
  if (account.value) {
    const names = { name: account.value.name, tool: provider.value?.name ?? '' }
    return { title: t('signIn.first', names), description: t('signIn.firstHint') }
  }
  if (seatId.value) return { title: t('signIn.seatTitle', { name: form.value.name }), description: t('signIn.seatHint') }
  if (use.value === 'gateway') return { title: t('signIn.keyTitle'), description: t('signIn.keyDescription') }
  return { title: t('signIn.addVendor', { vendor: vendorText.value }) }
})

const running = computed(() => ['wait', 'link', 'code'].includes(step.value))
const waitText = computed(() => {
  const state = signIn.value?.state
  if (state === 'starting' || state === 'checking') return t(`signIn.wait.${state}`)
  const by = signIn.value?.method ?? 'browser'
  return t(`signIn.wait.${by === 'link' || by === 'device_code' ? 'browser' : by}`)
})
const result = computed(() => [account.value?.name, vendorText.value].filter(Boolean).join(' · '))
</script>

<template>
  <Sheet v-model:open="open" v-bind="head" :label="t('signIn.addTitle')" :width="step === 'vendor' ? 600 : 440">
    <VendorStep v-if="step === 'vendor'" @vendor="go.chooseVendor" @key="go.chooseKey" />
    <FormStep
      v-else-if="step === 'form' && provider"
      v-model="form"
      v-model:key-vendor="keyVendor"
      v-model:color="color"
      :provider="provider"
      :vendor="vendor"
      :account="account"
      :seat="!!seatId"
      :key-vendors="use === 'gateway' && !account ? keyVendors : undefined"
    />
    <template v-else-if="signIn">
      <LinkStep v-if="step === 'link'" :sign-in="signIn" :busy="run.busy.value || signIn.state === 'checking'" @paste="run.paste" />
      <CodeStep v-else-if="step === 'code'" :sign-in="signIn" :icon="icon" />
      <Halo
        v-else-if="step === 'wait'"
        :icon="icon"
        state="running"
        :title="waitText"
        :description="signIn.state === 'waiting_browser' ? t('signIn.wait.hint') : undefined"
      >
        <UiButton v-if="signIn.url" kind="link" icon="open" @click="openExternal(signIn.url)">{{ t('signIn.wait.openHere') }}</UiButton>
      </Halo>
      <Halo
        v-else-if="step === 'failed'"
        icon="warn"
        state="bad"
        :title="t('signIn.failed')"
        :description="reasonText(signIn.message) || t('signIn.expired')"
      >
        <UiButton v-if="traceLog(signIn.trace_id)" kind="link" @click="traceLog(signIn.trace_id)?.()">{{ t('common.viewLog') }}</UiButton>
      </Halo>
      <Halo v-else icon="check" state="good" :title="t(renewing ? 'signIn.restored' : 'signIn.done')" :description="result">
        <p v-if="signIn.message" class="tp-sub tp-warn">{{ reasonText(signIn.message) }}</p>
      </Halo>
    </template>

    <template v-if="running && account?.has_otp">
      <p class="tp-sub middle">{{ t('signIn.code') }}</p>
      <OtpBox :account="account" />
    </template>
    <p v-if="running && choice" class="middle">
      <UiButton kind="link" @click="run.stop()">{{ t(step === 'wait' ? 'signIn.otherMethod' : 'signIn.changeMethod') }}</UiButton>
    </p>

    <template v-if="step === 'form' || step === 'failed' || step === 'done'" #footer>
      <UiButton v-if="step === 'form'" kind="primary" wide :loading="run.busy.value" :disabled="!ready" @click="go.start">
        {{ t(`signIn.method.${method}.action`) }}
      </UiButton>
      <UiButton v-else-if="step === 'failed'" kind="primary" wide @click="run.stop()">{{ t('signIn.tryAgain') }}</UiButton>
      <UiButton v-else-if="provider" kind="primary" wide @click="go.next">{{ t('signIn.next', { tool: provider.name }) }}</UiButton>
      <UiButton v-else kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.middle {
  margin-top: 14px;
  text-align: center;
}
</style>
