<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account, AccountUpdate } from '../../api'
import { useAccountActions } from '../../useAccountActions'
import { addressOf } from '../../signInForm'
import { useVendors } from '../../vendors'
import AddressField from '../AddressField.vue'

/** Update an API account's base URL and/or rotate its API key in one step. */
const props = defineProps<{ account: Account }>()
const open = defineModel<boolean>('open', { required: true })

const actions = useAccountActions()
const { providerById } = useVendors()

const baseUrl = ref('')
const apiKey = ref('')
const busy = ref(false)

const provider = computed(() => providerById.value.get(props.account.provider))
const needsBaseUrl = computed(() => provider.value?.needs_base_url ?? false)
/** The address as the field shows it: the service's own where the account has no other. */
const before = computed(() => props.account.base_url ?? provider.value?.default_base_url ?? '')
/** And as the account gets it. */
const address = computed(() => (provider.value ? addressOf(baseUrl.value, provider.value) : null))

function hostOf(url: string | null | undefined): string {
  const raw = (url ?? '').trim()
  if (!raw) return ''
  try {
    return new URL(raw).host.toLowerCase()
  } catch {
    return raw.toLowerCase()
  }
}

const hostChanged = computed(() => hostOf(baseUrl.value) !== hostOf(before.value))
const keyRequired = computed(() => hostChanged.value && !!props.account.key_hint)
const trimmedUrl = computed(() => baseUrl.value.trim())
const trimmedKey = computed(() => apiKey.value.trim())
const hasChange = computed(() => address.value !== props.account.base_url || trimmedKey.value.length > 0)
const ready = computed(() => {
  if (!hasChange.value) return false
  if (needsBaseUrl.value && !trimmedUrl.value) return false
  if (keyRequired.value && !trimmedKey.value) return false
  return true
})

watch(
  () => [open.value, props.account.id] as const,
  ([isOpen]) => {
    if (!isOpen) return
    baseUrl.value = before.value
    apiKey.value = ''
  },
  { immediate: true },
)

async function submit() {
  if (!ready.value || busy.value) return
  busy.value = true
  try {
    const body: AccountUpdate = {}
    if (address.value !== props.account.base_url) body.base_url = address.value
    if (trimmedKey.value) body.api_key = trimmedKey.value
    if (await actions.change(props.account, body)) {
      toastDone(t('accounts.endpointUpdated'))
      open.value = false
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('accounts.endpointTitle')"
    :description="account.name"
    :width="660"
  >
    <AddressField v-if="provider" v-model="baseUrl" :provider="provider" />
    <TextField
      v-model="apiKey"
      :label="t(keyRequired ? 'accounts.endpointKeyRequired' : 'accounts.endpointKeyOptional')"
      :hint="t(keyRequired ? 'accounts.endpointHostKeyHint' : 'accounts.endpointKeyHint')"
      type="password"
      autocomplete="off"
      mono
      reveal
    />
    <template #footer>
      <UiButton kind="primary" wide :loading="busy" :disabled="!ready" @click="submit">
        {{ t('common.save') }}
      </UiButton>
    </template>
  </Sheet>
</template>
