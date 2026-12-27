<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { leftText } from '@/features/accounts/quota'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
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
import { bindingBody, bindingChoices, bindingFrom, bindingKey } from '../bindings'
import { isLive } from '../state'
import { bindingOf, useWindowForm } from '../windowForm'

/** 换账号: another account or pool for a window. An open one finishes its step and opens again. */
const form = useWindowForm()
const api = useInstanceApi()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const signIn = useSignInFlow()
const { vendorIcon, providerById } = useVendors()

const target = computed(() => windows.data.value?.find((w) => w.id === form.switching))
const shown = useLast(() => target.value)
const open = computed({ get: () => !!target.value, set: (is) => is || (form.switching = null) })
const live = computed(() => !!shown.value && isLive(shown.value))
const keep = ref<'keep' | 'new' | null>('keep')
watch(open, (is) => is && (keep.value = 'keep'))

const options = computed(() => {
  const window = shown.value
  if (!window) return []
  const now = bindingKey(bindingOf(window))
  return bindingChoices(window.provider, pools.data.value ?? [], accounts.data.value ?? []).map((choice) => {
    const value = bindingKey(choice)
    if (choice.kind === 'account') {
      const { account, login } = choice
      return { value, icon: vendorIcon(account.vendor_id), label: account.name, hint: leftText({ quota: login.quota }), chosen: value === now }
    }
    const next = choice.pool.next_account_id ? accounts.byId.value.get(choice.pool.next_account_id)?.name : undefined
    const hint = next ? t('windows.poolPicks', { name: next }) : t('pools.nobody')
    return { value, icon: 'pool', label: choice.pool.name, hint, chosen: value === now }
  })
})

async function choose(key: string) {
  const window = shown.value
  if (!window) return
  const body = { ...bindingBody(bindingFrom(key)), keep_conversation: keep.value !== 'new' }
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
    <OptionList :options="options" :label="t('windows.which')" @choose="choose" />
    <UiButton kind="link" icon="plus" class="add" @click="addAccount">{{ t('windows.addAccount') }}</UiButton>
  </Sheet>
</template>

<style scoped>
.keep {
  margin: 16px 0 8px;
}

.add {
  margin-top: 14px;
}
</style>
