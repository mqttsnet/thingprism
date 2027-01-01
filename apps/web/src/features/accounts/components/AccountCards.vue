<script setup lang="ts">
import { computed, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import { CardGrid } from '@/shared/ui/card'

import type { Account } from '../api'
import type { StateContext } from '../state'
import { useAccountCard } from '../useAccountCard'
import type { Provider } from '../vendors'
import AccountButtons from './AccountButtons.vue'
import ClientAuthSwitchSheet from './ClientAuthSwitchSheet.vue'

/** The same accounts as cards. */
const props = defineProps<{ accounts: readonly Account[]; context: StateContext; current?: string | null }>()
const selected = defineModel<ReadonlySet<string>>('selected')
const emit = defineEmits<{ open: [id: string] }>()

/** The tool whose default is being changed. */
const switching = ref<Provider | null>(null)
const choosing = computed({ get: () => switching.value !== null, set: (open) => !open && (switching.value = null) })
const card = useAccountCard({ context: () => props.context, switchDefault: (provider) => (switching.value = provider) })
</script>

<template>
  <CardGrid
    v-model:selected="selected"
    kind="account"
    :items="accounts"
    :card="card"
    :current="current"
    opens
    :select-label="(account) => t('accounts.select', { name: account.name })"
    testid="account-item"
    @open="(account) => emit('open', account.id)"
  >
    <template #actions="{ item }"><AccountButtons :account="item" named /></template>
  </CardGrid>
  <ClientAuthSwitchSheet v-model:open="choosing" :provider="switching" />
</template>
