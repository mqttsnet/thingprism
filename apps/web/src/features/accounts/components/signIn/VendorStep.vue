<script setup lang="ts">
import { computed, ref } from 'vue'

import { useCustomToolFlow } from '@/features/customTools/flow'
import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { t } from '@/shared/i18n/text'
import Banner from '@/shared/ui/Banner.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountRights } from '../../useAccountRights'
import { calledSo, useVendors, vendorName, type Use, type VendorInfo } from '../../vendors'

/** Whose account it is. API keys come last, behind one entry: they are for the gateway only. */
const props = defineProps<{ /** What the account is wanted for, where that is known already. */ use?: Use }>()
const emit = defineEmits<{ vendor: [vendor: VendorInfo]; key: [] }>()

const { vendors } = useVendors()
/** Said before anything is chosen: on a server, tools and sign-ins need a computer of one's own. */
const { ready, lacks } = useComputers('manage')
const connect = useConnectFlow()
const custom = useCustomToolFlow()

const usesOf = (vendor: VendorInfo) => [
  ...(vendor.work ? [t('signIn.useWork')] : []),
  ...(vendor.chat ? [t('signIn.useChat')] : []),
]
const wanted = computed(() => (props.use === 'gateway' ? undefined : props.use))
const words = ref('')
const found = computed(() => vendors.value.filter((v) => calledSo(v, words.value)))
const groups = computed(() =>
  (['intl', 'cn'] as const)
    .map((region) => ({ region, vendors: found.value.filter((v) => v.region === region && !v.added && usesOf(v).length && (!wanted.value || v[wanted.value])) }))
    .filter((group) => group.vendors.length),
)
const { manages } = useAccountRights()
const forWork = computed(() => wanted.value !== 'chat')
const added = computed(() => (forWork.value ? found.value.filter((v) => v.added) : []))
/** A command is run on the computer it is added to, so only on one of one's own. */
const adds = computed(() => forWork.value && ready.value.some((d) => d.mine))
/** Keys are the workspace's, so only who looks after its accounts adds them. */
const keys = computed(() => manages.value && !wanted.value && vendors.value.some((v) => v.gateway))
</script>

<template>
  <Banner v-if="lacks === 'computer'" icon="pc" class="first" data-testid="needs-computer">
    {{ t('signIn.connectFirst') }}
    <template #action><UiButton size="s" @click="connect.start">{{ t('devices.connect.title') }}</UiButton></template>
  </Banner>
  <SearchField v-model="words" class="find" :label="t('signIn.find')" :placeholder="t('signIn.find')" />
  <EmptyState v-if="!groups.length && !added.length" icon="search" :title="t('signIn.notFound', { words: words.trim() })" :description="adds ? t('signIn.notFoundHint') : undefined" />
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
  <section v-if="keys || added.length || adds">
    <h3 class="tp-heading">{{ t('signIn.region.other') }}</h3>
    <div class="grid">
      <button v-for="tool in added" :key="tool.id" type="button" @click="emit('vendor', tool)">
        <Tile :icon="tool.icon" size="l" />
        <b class="tp-ellipsis">{{ tool.name }}</b>
        <span class="tp-sub">{{ t('signIn.useWork') }}</span>
      </button>
      <button v-if="adds" type="button" data-testid="custom-tool" @click="custom.open({ kind: 'add' })">
        <Tile icon="run" size="l" />
        <b>{{ t('customTool.short') }}</b>
        <span class="tp-sub">{{ t('customTool.shortHint') }}</span>
      </button>
      <button v-if="keys" type="button" @click="emit('key')">
        <Tile icon="key" size="l" />
        <b>{{ t('signIn.apiKey') }}</b>
        <span class="tp-sub">{{ t('signIn.useGateway') }}</span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.find {
  width: 100%;
  margin-top: 14px;
}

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
