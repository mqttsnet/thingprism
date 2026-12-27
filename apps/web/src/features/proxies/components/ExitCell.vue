<script setup lang="ts">
import { computed } from 'vue'

import { countryName } from '@/shared/icons/flags'
import { t } from '@/shared/i18n/text'
import Flag from '@/shared/ui/Flag.vue'

import { useProxies, type Proxy } from '../api'
import { exitOf } from '../state'
import { placeText } from '../texts'

/** Where the proxy comes out, and what is odd about it: another country, or the same address twice. */
const props = defineProps<{ proxy: Proxy }>()
const proxies = useProxies()

const exit = computed(() => exitOf(props.proxy))
const twin = computed(() => (props.proxy.same_exit_as ? proxies.byId.value.get(props.proxy.same_exit_as) : undefined))
const changed = computed(() => props.proxy.state === 'changed' && props.proxy.pending_exit)
</script>

<template>
  <span class="exit">
    <Flag v-if="exit?.country" :country="exit.country" size="l" />
    <span v-if="changed" class="words">
      <b class="tp-warn">{{ t('proxies.becameTo', { place: countryName(proxy.pending_exit?.country ?? '') }) }}</b>
      <span class="tp-sub">{{ t('proxies.wasFrom', { place: countryName(proxy.exit?.country ?? '') }) }}</span>
    </span>
    <span v-else class="words">
      <span>{{ placeText(exit) || (proxy.state === 'down' ? t('proxies.state.down') : '—') }}</span>
      <span class="tp-sub" :class="{ 'tp-warn': twin }">{{ twin ? t('proxies.sameExit', { name: twin.name }) : exit?.ip }}</span>
    </span>
  </span>
</template>

<style scoped>
.exit {
  display: flex;
  align-items: center;
  gap: 12px;
}

.words {
  display: grid;
  min-width: 0;
}

b {
  font-weight: 600;
}
</style>
