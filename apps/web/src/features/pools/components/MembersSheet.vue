<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import AccountPicker from '@/features/accounts/components/AccountPicker.vue'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Pool } from '../api'
import { candidates } from '../candidates'
import { withAccounts } from '../order'
import { usePoolActions } from '../usePoolActions'

/** 加成员: which accounts belong to the pool. One that is in another pool moves over. */
const props = defineProps<{ pool: Pool }>()
const open = defineModel<boolean>('open', { required: true })
const accounts = useAccounts()
const { providerName } = useVendors()
const actions = usePoolActions()

const chosen = ref<ReadonlySet<string>>(new Set())
watch(open, (is) => is && (chosen.value = new Set(props.pool.members.map((m) => m.account_id))))
const options = computed(() => candidates(accounts.data.value ?? [], props.pool))

async function save() {
  if (await actions.setMembers(props.pool, withAccounts(props.pool.members, chosen.value))) open.value = false
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('pools.addMember')"
    :description="t('pools.only', { pool: pool.name, tool: pool.use === 'gateway' ? t('pools.apiKeys') : providerName(pool.provider) })"
    :width="720"
  >
    <AccountPicker v-model="chosen" :options="options" :label="t('pools.members')" />
    <template #footer><UiButton kind="primary" wide @click="save">{{ t('common.save') }}</UiButton></template>
  </Sheet>
</template>
