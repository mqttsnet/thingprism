<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import AccountPicker from '@/features/accounts/components/AccountPicker.vue'
import { ignoresProxy, ignoresProxyText, useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Proxy } from '../api'
import { useProxyActions } from '../useProxyActions'

/** 分配给账号: exactly the ticked accounts use this proxy. */
const proxy = defineModel<Proxy | null>('proxy', { required: true })
const accounts = useAccounts()
const actions = useProxyActions()

const shown = useLast(() => proxy.value ?? undefined)
const open = computed({ get: () => !!proxy.value, set: (is) => is || (proxy.value = null) })
const chosen = ref<ReadonlySet<string>>(new Set())
watch(proxy, (p) => p && (chosen.value = new Set(actions.usersOf(p).map((a) => a.id))))
const options = computed(() => (accounts.data.value ?? []).map((account) => ({ id: account.id, account })))

/** Whoever is no longer ticked goes out without any proxy: said before it is saved. */
const taken = computed(() => (shown.value ? actions.usersOf(shown.value).filter((a) => !chosen.value.has(a.id)).length : 0))

const { providerById } = useVendors()
/** The first tool among the chosen that would not keep to it. */
const deaf = computed(() =>
  options.value
    .filter((o) => chosen.value.has(o.id))
    .flatMap((o) => o.account.logins.map((login) => providerById.value.get(login.provider)))
    .find(ignoresProxy),
)

const busy = ref(false)
async function save() {
  if (!shown.value) return
  busy.value = true
  if (await actions.assign(shown.value, chosen.value)) open.value = false
  busy.value = false
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('proxies.assignTitle', { name: shown?.name ?? '' })" :description="t('proxies.assignHint')">
    <AccountPicker v-model="chosen" :options="options" :label="t('nav.accounts')" />
    <p v-if="taken" class="tp-sub tp-warn">{{ t('proxies.assignTaken', { count: taken }) }}</p>
    <p v-if="deaf" class="tp-sub tp-warn">{{ ignoresProxyText(deaf) }}</p>
    <template #footer><UiButton kind="primary" wide :loading="busy" @click="save">{{ t('common.save') }}</UiButton></template>
  </Sheet>
</template>
