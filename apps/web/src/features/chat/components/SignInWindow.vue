<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'

import { useChatPages } from '../useChat'
import EmbeddedStage from './EmbeddedStage.vue'
import WindowStage from './WindowStage.vue'

/**
 * Signing in on a vendor's website, inside 添加账号: opens the page of the login that is being made and
 * waits. On desktop, renders directly inside the sheet via EmbeddedStage so signing in finishes
 * automatically without leaving the app; falls back to WindowStage in a browser.
 */
const props = defineProps<{ accountId: string; provider: string }>()
const pages = useChatPages()
const accounts = useAccounts()
const { providerById, providerIcon } = useVendors()

const view = computed(() => pages.viewOf(props.accountId))
const account = computed(() => accounts.byId.value.get(props.accountId) ?? { has_otp: false })
const inApp = computed(() => (view.value?.engine === 'embedded' && view.value.state !== 'closed' ? view.value : undefined))
const detached = ref(false)

const open = () => void pages.open(props.accountId)
onMounted(open)
watch(() => props.accountId, open)
</script>

<template>
  <EmbeddedStage
    v-if="inApp"
    v-model:detached="detached"
    :view="inApp"
    :icon="providerIcon(provider)"
    in-dialog
    @outside="pages.openOutside(accountId)"
  />
  <WindowStage
    v-else
    :account="account"
    :provider="providerById.get(provider)"
    :icon="providerIcon(provider)"
    :view="view"
    :needs-login="view?.signed_in !== true"
    :busy="pages.busy.value"
    @open="open"
    @in-app="pages.preferEmbedded(accountId)"
    @close="view && pages.close(view)"
    @confirm="view && pages.confirmSignIn(view)"
  />
</template>
