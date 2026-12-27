<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'

import { useChatPages } from '../useChat'
import WindowStage from './WindowStage.vue'

/**
 * Signing in on a vendor's website, inside 添加账号: opens the page of the login that is being made and
 * waits. Mounted for a sign-in with the method `window`; the sign-in itself ends as every other one.
 */
const props = defineProps<{ accountId: string; provider: string }>()
const pages = useChatPages()
const accounts = useAccounts()
const { providerById, providerIcon } = useVendors()

const view = computed(() => pages.viewOf(props.accountId))
const account = computed(() => accounts.byId.value.get(props.accountId) ?? { has_otp: false })

const open = () => void pages.open(props.accountId)
onMounted(open)
watch(() => props.accountId, open)
</script>

<template>
  <WindowStage
    :account="account"
    :provider="providerById.get(provider)"
    :icon="providerIcon(provider)"
    :view="view"
    :needs-login="view?.signed_in !== true"
    :busy="pages.busy.value"
    @open="open"
    @close="view && pages.close(view)"
    @confirm="view && pages.confirmSignIn(view)"
  />
</template>
