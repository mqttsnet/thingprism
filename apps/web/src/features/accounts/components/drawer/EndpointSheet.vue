<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account, AccountUpdate } from '../../api'
import { useAccountActions } from '../../useAccountActions'
import { useVendors } from '../../vendors'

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

function hostOf(url: string | null | undefined): string {
  const raw = (url ?? '').trim()
  if (!raw) return ''
  try {
    return new URL(raw).host.toLowerCase()
  } catch {
    return raw.toLowerCase()
  }
}

const hostChanged = computed(() => hostOf(baseUrl.value) !== hostOf(props.account.base_url))
const keyRequired = computed(() => hostChanged.value && !!props.account.key_hint)
const trimmedUrl = computed(() => baseUrl.value.trim())
const trimmedKey = computed(() => apiKey.value.trim())
const hasChange = computed(() => trimmedUrl.value !== (props.account.base_url ?? '') || trimmedKey.value.length > 0)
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
    baseUrl.value = props.account.base_url ?? ''
    apiKey.value = ''
  },
  { immediate: true },
)

async function submit() {
  if (!ready.value || busy.value) return
  busy.value = true
  try {
    const body: AccountUpdate = {}
    if (trimmedUrl.value !== (props.account.base_url ?? '')) body.base_url = trimmedUrl.value || null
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
    :width="520"
  >
    <TextField
      v-model="baseUrl"
      :label="t(needsBaseUrl ? 'signIn.address' : 'signIn.addressOptional')"
      :hint="needsBaseUrl ? undefined : t('signIn.addressOptionalHint')"
      :placeholder="t('signIn.addressExample')"
      type="url"
      mono
    />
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
