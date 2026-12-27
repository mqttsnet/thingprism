<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useAccounts } from '@/features/accounts/api'
import AccountStateText from '@/features/accounts/components/AccountStateText.vue'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { useVendors } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Tile from '@/shared/ui/Tile.vue'

/** Whose sign-ins are kept on this computer. Each leads to the account. */
const props = defineProps<{ deviceId: string }>()
const accounts = useAccounts()
const { context } = useAccountContext()
const { vendorIcon } = useVendors()
const router = useRouter()
const workspaceId = useWorkspaceId()
const here = computed(() => (accounts.data.value ?? []).filter((a) => a.device_id === props.deviceId))
const linkTo = (id: string) => router.resolve({ name: 'accounts', params: { workspaceId: workspaceId.value }, query: { id } })
</script>

<template>
  <DrawerSection v-if="here.length" :title="t('nav.accounts')">
    <RouterLink v-for="account in here" :key="account.id" class="row" :to="linkTo(account.id)">
      <Tile :icon="vendorIcon(account.vendor_id)" size="s" />
      <b class="tp-ellipsis">{{ account.name }}</b>
      <span class="tp-sub"><AccountStateText :account="account" :context="context" /></span>
    </RouterLink>
  </DrawerSection>
</template>

<style scoped>
.row {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 40px;
  color: inherit;
  text-decoration: none;
}

b {
  flex: 1;
  min-width: 0;
  font-weight: 500;
}
</style>
