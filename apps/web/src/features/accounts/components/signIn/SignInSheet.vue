<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { useLaunch } from '@/features/instances/useLaunch'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Halo from '@/shared/ui/Halo.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useKeyTest } from '../../keyTest'
import { useAccountActions } from '../../useAccountActions'
import { useSignInFlow } from '../../signInFlow'
import { whereOf } from '../../signInForm'
import { useSignInSteps } from '../../useSignInSteps'
import { vendorName } from '../../vendors'
import CodeStep from './CodeStep.vue'
import FailedStep from './FailedStep.vue'
import FormStep from './FormStep.vue'
import LinkStep from './LinkStep.vue'
import QuickOtpBar from './QuickOtpBar.vue'
import VendorStep from './VendorStep.vue'
import WaitStep from './WaitStep.vue'

/** The site of a chat inside this sheet; it comes with the chat page, and only when it is needed. */
const SignInWindow = defineAsyncComponent(() => import('@/features/chat/components/SignInWindow.vue'))

/** Adding an account and signing in again. Mounted once in the frame (../../shell.ts). */
const flow = useSignInFlow()
const accountActions = useAccountActions()
const keyTest = useKeyTest()
const { allowed } = useWorkspace()
const { launchAccount } = useLaunch()
const { step, vendor, provider, account, use, form, color, keyVendor, keyVendors, renewing, seatId, offer, ready, choice, run, method, ...go } = useSignInSteps()

const open = computed({ get: () => flow.request !== null, set: (is) => is || flow.close() })
const signIn = computed(() => run.current.value)
const icon = computed(() => vendor.value?.icon ?? 'users')
const vendorText = computed(() => (vendor.value ? vendorName(vendor.value) : ''))
const computers = useComputers('manage')
const connect = useConnectFlow()
const deviceId = computed(() => form.value.deviceId || computers.ready.value[0]?.id || null)
/** A key needs no computer; everything else is signed in to on one. */
const lacks = computed(() => (provider.value?.kind === 'api' ? null : computers.lacks.value))
/** Signing in on a website happens in its own window, which is part of this sheet. */
const onSite = computed(() => step.value === 'wait' && signIn.value?.method === 'window')

/** Steps with a large sign in the middle have their title there. */
const head = computed<{ title?: string; description?: string }>(() => {
  if (step.value === 'vendor') return { title: t('signIn.addTitle'), description: t('signIn.addHint') }
  if (step.value === 'link') return { title: t('signIn.link.title'), description: t('signIn.link.hint') }
  // The site lies above our page: the cross needs a place of its own.
  if (onSite.value) return { title: t('signIn.onSite', { vendor: vendorText.value || (provider.value?.name ?? '') }) }
  if (step.value !== 'form') return {}
  if (account.value && renewing.value) return { title: t('signIn.again', { name: account.value.name }), description: t('signIn.sameEnvironment') }
  if (account.value) {
    const names = { name: account.value.name, tool: provider.value?.name ?? '' }
    return { title: t('signIn.first', names), description: t('signIn.firstHint') }
  }
  if (seatId.value) return { title: t('signIn.seatTitle', { name: form.value.name }), description: t('signIn.seatHint') }
  // Where an offered key goes is settled, and the form says so.
  if (offer.value) return { title: t('signIn.keyTitle') }
  if (use.value === 'gateway') return { title: t('signIn.keyTitle'), description: t('signIn.keyDescription') }
  return { title: t('signIn.addVendor', { vendor: vendorText.value }), description: t('signIn.ownEnvironment') }
})

const running = computed(() => ['wait', 'link', 'code'].includes(step.value))
const waitText = computed(() => {
  const state = signIn.value?.state
  if (state === 'starting' || state === 'checking') return t(`signIn.wait.${state}`)
  const by = signIn.value?.method ?? 'browser'
  if (by === 'browser' && form.value.place === 'builtin') return t('signIn.wait.window')
  return t(`signIn.wait.${by === 'link' || by === 'device_code' ? 'browser' : by}`)
})
/** What it waits for: another sign-in that is still going on, or somebody. */
const waitHint = computed(() => reasonText(signIn.value?.message) || (signIn.value?.state === 'waiting_browser' ? t('signIn.wait.hint') : undefined))
const action = computed(() => {
  // Nothing opens for an added tool: people sign in inside it later.
  if (vendor.value?.added) return t('common.add')
  const where = provider.value && whereOf(form.value, provider.value)
  return t(where ? `signIn.where.${where}.action` : `signIn.method.${method.value}.action`)
})
/** An account that is called like its service is named once. */
const result = computed(() => [...new Set([account.value?.name, vendorText.value])].filter(Boolean).join(' · '))
const canOpenWork = computed(() => !!account.value && account.value.kind === 'tool' && account.value.status !== 'paused')
/** The service gave no list of its models; once somebody has typed them there is nothing left to say. */
const noList = computed(() => signIn.value?.message?.code === 'try_no_list')
const named = ref<string | null>(null)
async function typeModels() {
  const id = signIn.value?.id
  if (id && account.value && (await accountActions.typeModels(account.value))) named.value = id
}
/** Adding a key only reads its list of models. */
function testKey() {
  if (!account.value) return
  const { id, name } = account.value
  open.value = false
  keyTest.open({ kind: 'account', accountId: id, name })
}
async function openNow() {
  if (!account.value) return
  const target = account.value
  open.value = false
  await launchAccount(target)
}
</script>

<template>
  <Sheet v-model:open="open" v-bind="head" :label="t('signIn.addTitle')" :width="onSite ? 1080 : step === 'vendor' ? 860 : step === 'form' ? 720 : 640">
    <VendorStep v-if="step === 'vendor'" :use="flow.request?.kind === 'add' ? flow.request.use : undefined" @vendor="go.chooseVendor" @key="(id) => go.chooseKey(id)" />
    <FormStep
      v-else-if="step === 'form' && provider"
      v-model="form"
      v-model:key-vendor="keyVendor"
      v-model:color="color"
      :provider="provider"
      :vendor="vendor"
      :account="account"
      :seat="!!seatId"
      :key-vendors="use === 'gateway' && !account && !offer ? keyVendors : undefined"
      :offered-for="offer?.host"
    />
    <template v-else-if="signIn">
      <LinkStep v-if="step === 'link'" :sign-in="signIn" :busy="run.busy.value || signIn.state === 'checking'" @paste="run.paste" />
      <CodeStep v-else-if="step === 'code'" :sign-in="signIn" :icon="icon" />
      <SignInWindow v-else-if="onSite" :account-id="signIn.account_id" :provider="signIn.provider" />
      <WaitStep
        v-else-if="step === 'wait'"
        :sign-in="signIn"
        :icon="icon"
        :title="waitText"
        :description="waitHint"
        :can-paste-link="!!provider?.login_methods.includes('link')"
        @link="go.byLink"
      />
      <FailedStep v-else-if="step === 'failed'" :sign-in="signIn" :provider="provider" :device-id="deviceId" @again="run.stop()" @link="go.byLink" @models="go.withModels" />
      <Halo v-else icon="check" state="good" :title="t(renewing ? 'signIn.restored' : 'signIn.done')" :description="result">
        <p v-if="signIn.message && !(noList && named === signIn.id)" class="tp-sub tp-warn">{{ reasonText(signIn.message) }}</p>
        <UiButton v-if="noList && named !== signIn.id" kind="link" icon="edit" @click="typeModels">{{ t('accounts.models.type') }}</UiButton>
        <UiButton v-if="account?.kind === 'api' && allowed('gateway.manage')" kind="link" icon="radar" @click="testKey">{{ t('accounts.test.now') }}</UiButton>
      </Halo>
    </template>

    <QuickOtpBar v-if="running" :account="account" />
    <p v-if="running && choice" class="middle">
      <UiButton kind="link" @click="run.stop()">{{ t(step === 'wait' ? 'signIn.otherMethod' : 'signIn.changeMethod') }}</UiButton>
    </p>

    <template v-if="step === 'form' || step === 'failed' || step === 'done'" #footer>
      <UiButton v-if="step === 'form' && lacks === 'computer'" kind="primary" wide icon="pc" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
      <UiButton v-else-if="step === 'form'" kind="primary" wide :loading="run.busy.value" :disabled="!ready || !!lacks" @click="go.start">
        {{ action }}
      </UiButton>
      <UiButton v-else-if="step === 'failed'" kind="primary" wide @click="run.stop()">{{ t('signIn.tryAgain') }}</UiButton>
      <UiButton v-else-if="provider" kind="primary" wide @click="go.next">{{ t('signIn.next', { tool: provider.name }) }}</UiButton>
      <div v-else class="done-actions">
        <UiButton v-if="canOpenWork" kind="primary" wide icon="run" @click="openNow">
          {{ t('signIn.openNow') }}
        </UiButton>
        <UiButton
          v-else-if="account && accountActions.canApplyToCli(account)"
          kind="primary"
          wide
          icon="swap"
          @click="accountActions.applyToCli(account)"
        >
          {{ t('accounts.action.applyCli') }}
        </UiButton>
        <div class="done-row">
          <UiButton v-if="!renewing && !seatId && !offer && vendor" wide icon="plus" @click="go.addAnother">
            {{ t('signIn.addAnother') }}
          </UiButton>
          <UiButton :kind="canOpenWork || (account && accountActions.canApplyToCli(account)) ? 'soft' : 'primary'" wide @click="open = false">
            {{ t('common.done') }}
          </UiButton>
        </div>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
.middle {
  margin-top: 14px;
  text-align: center;
}

.done-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.done-row {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  gap: 8px;
}
</style>
