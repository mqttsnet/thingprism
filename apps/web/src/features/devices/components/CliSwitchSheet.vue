<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { useVendors, type Provider } from '@/features/accounts/vendors'
import { usePools } from '@/features/pools/api'
import { vendor } from '@/providers/registry'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDeviceApi, type Device } from '../api'
import { compatibleAccounts } from '../cliTools'

/** One-click CLI config switcher: connect a local CLI to either a ThingPrism gateway pool or a single API account. */
const props = defineProps<{
  device: Device
  provider: Provider | null
  activeModel?: string | null
  activeSmallModel?: string | null
}>()
const open = defineModel<boolean>('open', { required: true })

const { allowed, workspace } = useWorkspace()
const api = useDeviceApi()
const accounts = useAccounts()
const pools = usePools()
const { providerById } = useVendors()

const target = ref('')
const model = ref('')
const smallModel = ref('')
/** Folded: left alone, small tasks go to the same model, which is right for most. */
const more = ref(false)
const busy = ref(false)

const canGateway = computed(() => !!workspace.value?.features.includes('gateway') && allowed('gateway.connect'))
const gatewayPools = computed(() => (canGateway.value ? (pools.data.value ?? []).filter((p) => p.use === 'gateway') : []))
/** A key written to a computer can be read there, so only who may change the keys chooses one; the others use the gateway. */
const matchingAccounts = computed(() =>
  props.provider && allowed('accounts.manage')
    ? compatibleAccounts(props.provider, accounts.data.value ?? [], providerById.value)
    : [],
)
const note = computed(() => vendor(props.provider?.id).switchNote)
const hasSmall = computed(() => !!props.provider?.cli_switch_small_model)
const needsModel = computed(() => !!props.provider?.cli_switch_needs_model)
const complete = computed(() => !!target.value && (!needsModel.value || !!model.value.trim()))

const options = computed(() => {
  const list: { value: string; label: string; hint?: string }[] = []
  if (canGateway.value) {
    for (const pool of gatewayPools.value) {
      list.push({
        value: `pool:${pool.id}`,
        label: t('devices.cli.gatewayPoolOption', { name: pool.name }),
        hint: t('devices.cli.gatewayPoolHint', { count: pool.members.length }),
      })
    }
    list.push({
      value: 'pool:all',
      label: t('devices.cli.gatewayAllOption'),
      hint: t('devices.cli.gatewayAllHint'),
    })
  }
  for (const acc of matchingAccounts.value) {
    const p = providerById.value.get(acc.provider)
    list.push({
      value: `account:${acc.id}`,
      label: acc.name,
      hint: [p?.name ?? acc.provider, acc.base_url].filter(Boolean).join(' · '),
    })
  }
  return list
})

watch(
  () => [open.value, props.provider?.id] as const,
  ([isOpen]) => {
    if (!isOpen) return
    model.value = props.activeModel ?? ''
    smallModel.value = props.activeSmallModel ?? ''
    more.value = !!props.activeSmallModel
    target.value = options.value[0]?.value ?? ''
  },
)

async function submit() {
  if (!props.provider || !complete.value || busy.value) return
  busy.value = true
  try {
    const models = { model: model.value.trim() || null, small_model: (hasSmall.value && smallModel.value.trim()) || null }
    const res = target.value.startsWith('pool:')
      ? await attempt(
          api.applyToolGateway(props.device.id, props.provider.id, {
            pool_id: target.value === 'pool:all' ? null : target.value.slice(5),
            ...models,
          }),
          t('common.failed'),
        )
      : await attempt(
          api.applyToolAccount(props.device.id, props.provider.id, {
            account_id: target.value.slice(8),
            ...models,
          }),
          t('common.failed'),
        )
    if (res) {
      toastDone(t('devices.cli.switched', { account: res.value.account_name, tool: props.provider.name, path: res.value.config_path }))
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
    :title="provider ? t('devices.cli.switchTitle', { tool: provider.name }) : ''"
    :description="t('devices.cli.switchSheetHint')"
    :width="700"
  >
    <p v-if="!options.length" class="tp-sub">{{ provider ? t('devices.cli.noCompatibleAccount', { tool: provider.name }) : '' }}</p>
    <template v-else>
      <SelectField v-model="target" :label="t('devices.cli.targetLabel')" :options="options" />
      <TextField
        v-model="model"
        :label="t(needsModel ? 'devices.cli.model' : 'devices.cli.modelOptional')"
        :hint="needsModel ? undefined : t('devices.cli.modelHint')"
        :placeholder="t('devices.cli.modelExample')"
        mono
      />
      <template v-if="hasSmall">
        <UiButton kind="link" :icon="more ? 'down' : 'next'" :aria-expanded="more" class="more" @click="more = !more">{{ t('windows.more') }}</UiButton>
        <TextField
          v-if="more"
          v-model="smallModel"
          :label="t('devices.cli.smallModel')"
          :hint="t('devices.cli.smallModelHint')"
          :placeholder="model.trim() || t('devices.cli.modelExample')"
          mono
        />
      </template>
      <p v-if="note" class="tp-sub">{{ t(note) }}</p>
    </template>
    <template #footer>
      <UiButton kind="primary" wide icon="swap" :loading="busy" :disabled="!complete" @click="submit">
        {{ t('devices.cli.applyNow') }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.more {
  justify-self: start;
}
</style>
