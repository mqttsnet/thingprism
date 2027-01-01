<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { leftText } from '@/features/accounts/quota'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
import ModelFields from '@/features/devices/components/ModelFields.vue'
import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import OptionList from '@/shared/ui/OptionList.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useInstanceApi, useInstances } from '../api'
import { bindingBody, bindingChoices, bindingFrom, bindingKey, isEmptyPool } from '../bindings'
import { useServices } from '../services'
import { isLive } from '../state'
import { bindingOf, useWindowForm } from '../windowForm'

/** 换账号: another account or pool for a window. An open one finishes its step and opens again. */
const form = useWindowForm()
const api = useInstanceApi()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const services = useServices()
const signIn = useSignInFlow()
const { vendorIcon, providerById } = useVendors()

const target = computed(() => windows.data.value?.find((w) => w.id === form.switching))
const shown = useLast(() => target.value)
const open = computed({ get: () => !!target.value, set: (is) => is || (form.switching = null) })
const live = computed(() => !!shown.value && isLive(shown.value))
const keep = ref<'keep' | 'new' | null>('keep')
watch(open, (is) => is && (keep.value = 'keep'))

const tool = computed(() => (shown.value ? providerById.value.get(shown.value.provider) : undefined))
const offered = computed(() => services.choicesFor(tool.value))
/** An API key or a pool of the gateway that was picked: now the model. */
const picked = ref('')
const model = ref('')
const smallModel = ref('')
const service = computed(() => offered.value.find((choice) => bindingKey(choice) === picked.value))
const nobody = computed(() => isEmptyPool(service.value))
const complete = computed(() => !nobody.value && (!tool.value?.cli_switch_needs_model || !!model.value.trim()))
watch(open, (is) => is && (picked.value = ''))

function pick(key: string) {
  if (!offered.value.some((choice) => bindingKey(choice) === key)) return void choose(key)
  const same = !!shown.value && key === bindingKey(bindingOf(shown.value))
  model.value = (same && shown.value?.model) || ''
  smallModel.value = (same && shown.value?.small_model) || ''
  picked.value = key
}

const options = computed(() => {
  const window = shown.value
  if (!window) return []
  const now = bindingKey(bindingOf(window))
  const others = offered.value.map((choice) => {
    const value = bindingKey(choice)
    const words = choice.kind === 'pool' ? { icon: 'pool', label: choice.pool.name, hint: t(isEmptyPool(choice) ? 'pools.noMembers' : 'windows.viaGateway') } : { icon: vendorIcon(choice.account.vendor_id), label: choice.account.name, hint: t('windows.viaKey') }
    return { value, ...words, chosen: value === (picked.value || now), group: t('windows.services') }
  })
  const mine = bindingChoices(window.provider, pools.data.value ?? [], accounts.data.value ?? []).map((choice) => {
    const value = bindingKey(choice)
    if (choice.kind === 'account') {
      const { account, login } = choice
      return { value, icon: vendorIcon(account.vendor_id), label: account.name, hint: leftText({ quota: login.quota }), chosen: !picked.value && value === now }
    }
    const next = choice.pool.next_account_id ? accounts.byId.value.get(choice.pool.next_account_id)?.name : undefined
    const hint = next ? t('windows.poolPicks', { name: next }) : t('pools.nobody')
    return { value, icon: 'pool', label: choice.pool.name, hint, chosen: !picked.value && value === now }
  })
  return [...mine, ...others]
})

async function choose(key: string) {
  const window = shown.value
  if (!window) return
  const models = service.value && key === picked.value ? { model: model.value.trim() || null, small_model: smallModel.value.trim() || null } : {}
  const body = { ...bindingBody(bindingFrom(key)), ...models, keep_conversation: keep.value !== 'new' }
  const done = !live.value ? 'windows.switched' : keep.value === 'new' ? 'windows.switchedNew' : 'windows.switchedKeep'
  if (!(await attempt(api.switchTo(window.id, body), t('common.failed')))) return
  open.value = false
  toastDone(t(done, { window: window.name, name: options.value.find((o) => o.value === key)?.label ?? '' }))
}

/** The new account is used at once. */
function addAccount() {
  const vendorId = shown.value && providerById.value.get(shown.value.provider)?.vendor_id
  if (vendorId) signIn.open({ kind: 'add', vendorId, use: 'work' }, (id) => void choose(bindingKey({ kind: 'account', id })))
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('windows.switchTitle', { name: shown?.name ?? '' })"
    :description="t(live ? 'windows.switchLive' : 'windows.switchLater')"
  >
    <template v-if="live">
      <Segmented
        v-model="keep"
        :label="t('windows.conversation')"
        :options="[
          { value: 'keep', label: t('windows.keep') },
          { value: 'new', label: t('windows.fresh') },
        ]"
        fill
        class="keep"
      />
      <p class="tp-sub">{{ t(keep === 'new' ? 'windows.freshHint' : 'windows.keepHint') }}</p>
    </template>
    <OptionList :options="options" :label="t('windows.which')" @choose="pick" />
    <template v-if="service && tool">
      <ModelFields :key="picked" v-model:model="model" v-model:small="smallModel" :tool="tool" :known="services.modelsFor(service)" :nobody="nobody" />
      <p v-if="live && keep === 'keep'" class="tp-sub">{{ t('windows.keepElsewhere') }}</p>
      <UiButton kind="primary" wide icon="swap" :disabled="!complete" class="go" @click="choose(picked)">{{ t('windows.changeAccount') }}</UiButton>
    </template>
    <UiButton kind="link" icon="plus" class="add" @click="addAccount">{{ t('windows.addAccount') }}</UiButton>
  </Sheet>
</template>

<style scoped>
.keep {
  margin: 16px 0 8px;
}

.go {
  margin-top: 14px;
}

.add {
  margin-top: 14px;
}
</style>
