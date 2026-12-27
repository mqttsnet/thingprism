<script setup lang="ts">
import { computed } from 'vue'

import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { t } from '@/shared/i18n/text'
import Banner from '@/shared/ui/Banner.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountRights } from '../../useAccountRights'
import { useVendors, vendorName, type Use, type VendorInfo } from '../../vendors'

/** Whose account it is. API keys come last, behind one entry: they are for the gateway only. */
const props = defineProps<{ /** What the account is wanted for, where that is known already. */ use?: Use }>()
const emit = defineEmits<{ vendor: [vendor: VendorInfo]; key: [] }>()

const { vendors } = useVendors()
/** Said before anything is chosen: on a server, tools and sign-ins need a computer of one's own. */
const { lacks } = useComputers('manage')
const connect = useConnectFlow()

const usesOf = (vendor: VendorInfo) => [
  ...(vendor.work ? [t('signIn.useWork')] : []),
  ...(vendor.chat ? [t('signIn.useChat')] : []),
]
const wanted = computed(() => (props.use === 'gateway' ? undefined : props.use))
const groups = computed(() =>
  (['intl', 'cn'] as const)
    .map((region) => ({ region, vendors: vendors.value.filter((v) => v.region === region && usesOf(v).length && (!wanted.value || v[wanted.value])) }))
    .filter((group) => group.vendors.length),
)
const { manages } = useAccountRights()
/** Keys are the workspace's, so only who looks after its accounts adds them. */
const keys = computed(() => manages.value && !wanted.value && vendors.value.some((v) => v.gateway))
</script>

<template>
  <Banner v-if="lacks === 'computer'" icon="pc" class="first" data-testid="needs-computer">
    {{ t('signIn.connectFirst') }}
    <template #action><UiButton size="s" @click="connect.start">{{ t('devices.connect.title') }}</UiButton></template>
  </Banner>
  <section v-for="group in groups" :key="group.region">
    <h3 class="tp-heading">{{ t(`signIn.region.${group.region}`) }}</h3>
    <div class="grid">
      <button v-for="vendor in group.vendors" :key="vendor.id" type="button" @click="emit('vendor', vendor)">
        <Tile :icon="vendor.icon" size="l" />
        <b>{{ vendorName(vendor) }}</b>
        <span class="tp-sub">{{ usesOf(vendor).join(' · ') }}</span>
      </button>
    </div>
  </section>
  <section v-if="keys">
    <h3 class="tp-heading">{{ t('signIn.region.key') }}</h3>
    <div class="grid">
      <button type="button" @click="emit('key')">
        <Tile icon="key" size="l" />
        <b>{{ t('signIn.apiKey') }}</b>
        <span class="tp-sub">{{ t('signIn.useGateway') }}</span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.first {
  margin-top: 14px;
}

h3 {
  margin: 14px 0 2px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
  gap: 4px 6px;
}

button {
  display: grid;
  gap: 4px;
  justify-items: center;
  align-content: start;
  padding: 10px 2px;
  border-radius: var(--tp-radius-card);
  font-size: 12.5px;
  text-align: center;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

button:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

button:active {
  transform: scale(0.97);
  transition-duration: 0.06s;
}

b {
  margin-top: 3px;
  font-weight: 600;
}

.tp-sub {
  font-size: 12px;
}
</style>
