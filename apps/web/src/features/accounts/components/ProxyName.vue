<script setup lang="ts">
import { computed } from 'vue'

import { useProxies } from '@/features/proxies/api'
import { t } from '@/shared/i18n/text'
import Flag from '@/shared/ui/Flag.vue'

/** Which way out an account takes: the flag of its address and the proxy's name, or 直连. */
const props = defineProps<{ proxyId: string | null }>()
const proxies = useProxies()
const proxy = computed(() => (props.proxyId ? proxies.byId.value.get(props.proxyId) : undefined))
</script>

<template>
  <span v-if="proxy" class="proxy">
    <Flag :country="(proxy.pending_exit ?? proxy.exit)?.country" />
    <span class="tp-ellipsis">{{ proxy.name }}</span>
  </span>
  <!-- Never 直连 for one the reader may not see: that would be wrong. -->
  <span v-else>{{ proxyId ? (proxies.isSuccess.value ? t('accounts.proxyNotShared') : '…') : t('accounts.direct') }}</span>
</template>

<style scoped>
.proxy {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  max-width: 100%;
}
</style>
