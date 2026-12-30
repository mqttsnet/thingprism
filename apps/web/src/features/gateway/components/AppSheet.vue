<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useGatewayModels, type GatewayApp } from '../api'
import { limitFromText, limitToText } from '../clients'
import { useGatewayActions } from '../useGatewayActions'

/** What one application may use and how much; and a new key when the old one got out. */
defineProps<{ /** Only who manages the gateway can give every key of the workspace. */ manages: boolean }>()
const app = defineModel<GatewayApp | null>('app', { required: true })
const pools = usePools()
const models = useGatewayModels()
const actions = useGatewayActions()

/** The pool it used was deleted: another one has to be chosen, nothing is taken for granted. */
const GONE = 'gone'
const shown = useLast(() => app.value ?? undefined)
const open = computed({ get: () => !!app.value, set: (is) => is || (app.value = null) })
const form = reactive({
  name: '',
  poolId: '',
  limit: '',
  dailyLimit: '',
  rpmLimit: '',
  expiresDate: '',
  which: 'all' as 'all' | 'some',
  models: new Set<string>(),
  mcp: false,
})
const newKey = ref<string | null>(null)

watch(app, (a) => {
  if (!a) return
  newKey.value = null
  Object.assign(form, {
    name: a.name,
    poolId: a.pool_gone ? GONE : (a.pool_id ?? ''),
    limit: limitToText(a.monthly_token_limit),
    dailyLimit: limitToText(a.daily_token_limit),
    rpmLimit: a.rpm_limit ? String(a.rpm_limit) : '',
    expiresDate: a.expires_at ? a.expires_at.slice(0, 10) : '',
    which: a.models ? 'some' : 'all',
    models: new Set(a.models ?? []),
    mcp: a.mcp,
  })
})

const limit = computed(() => limitFromText(form.limit))
const dailyLimit = computed(() => limitFromText(form.dailyLimit))
const rpmLimit = computed<number | null | undefined>(() => {
  const raw = form.rpmLimit.trim()
  if (!raw) return null
  const num = Number(raw)
  return Number.isInteger(num) && num >= 1 && num <= 10_000 ? num : undefined
})
/** Names it may use already stay in the list, even when the model is off now. */
const names = computed(() => [...new Set([...(models.data.value ?? []).filter((m) => m.enabled).map((m) => m.name), ...form.models])])
const which = computed({ get: () => form.which, set: (value) => value && (form.which = value) })
const none = computed(() => form.which === 'some' && form.models.size === 0)
const ready = computed(
  () => limit.value !== undefined && dailyLimit.value !== undefined && rpmLimit.value !== undefined && !none.value && form.poolId !== GONE,
)

async function save() {
  if (!shown.value || !ready.value || limit.value === undefined || dailyLimit.value === undefined || rpmLimit.value === undefined) return
  const expiresAt = form.expiresDate.trim() ? `${form.expiresDate.trim()}T23:59:59Z` : null
  const done = await actions.changeApp(shown.value, {
    name: form.name.trim() || shown.value.name,
    pool_id: form.poolId || null,
    monthly_token_limit: limit.value,
    daily_token_limit: dailyLimit.value,
    rpm_limit: rpmLimit.value,
    expires_at: expiresAt,
    models: form.which === 'all' ? null : [...form.models],
    mcp: form.mcp,
  })
  if (done) open.value = false
}

const toggle = (name: string) => form.models.delete(name) || form.models.add(name)
async function rotate() {
  if (shown.value) newKey.value = await actions.rotate(shown.value)
}
</script>

<template>
  <Sheet v-model:open="open" :title="shown?.name ?? ''" :description="t('gateway.keyIs', { hint: shown?.key_hint ?? '' })">
    <TextField v-model="form.name" :label="t('common.name')" />
    <SelectField
      v-model="form.poolId"
      :label="t('gateway.whichPool')"
      :options="[
        ...(form.poolId === GONE ? [{ value: GONE, label: t('gateway.poolGone'), disabled: true }] : []),
        ...(manages ? [{ value: '', label: t('gateway.everyKey') }] : []),
        ...(pools.data.value ?? []).filter((p) => p.use === 'gateway').map((p) => ({ value: p.id, label: p.name })),
      ]"
    />
    <TextField
      v-model="form.limit"
      :label="t('gateway.monthLimit')"
      :placeholder="t('gateway.noLimit')"
      :hint="t('gateway.monthLimitHint')"
      :error="limit === undefined ? t('gateway.limitWrong') : null"
      autocomplete="off"
    />
    <TextField
      v-model="form.dailyLimit"
      :label="t('gateway.dailyLimit')"
      :placeholder="t('gateway.noLimit')"
      :hint="t('gateway.dailyLimitHint')"
      :error="dailyLimit === undefined ? t('gateway.limitWrong') : null"
      autocomplete="off"
    />
    <TextField
      v-model="form.rpmLimit"
      type="number"
      min="1"
      max="10000"
      :label="t('gateway.rpmLimit')"
      :placeholder="t('gateway.noLimit')"
      :hint="t('gateway.rpmLimitHint')"
      :error="rpmLimit === undefined ? t('gateway.rpmWrong') : null"
      autocomplete="off"
    />
    <TextField
      v-model="form.expiresDate"
      type="date"
      :label="t('gateway.expiresAt')"
      :hint="t('gateway.expiresAtHint')"
    />
    <SettingRow :title="t('gateway.whichModels')" dense class="models">
      <Segmented
        v-model="which"
        :label="t('gateway.whichModels')"
        :options="[
          { value: 'all', label: t('common.all') },
          { value: 'some', label: t('gateway.chosen') },
        ]"
      />
    </SettingRow>
    <div v-if="form.which === 'some'" class="names" role="group" :aria-label="t('gateway.whichModels')">
      <label v-for="name in names" :key="name"><input type="checkbox" class="tp-checkbox" :checked="form.models.has(name)" @change="toggle(name)" />{{ name }}</label>
      <p v-if="none" class="tp-sub tp-warn">{{ t('gateway.chooseOne') }}</p>
    </div>
    <SettingRow :title="t('gateway.offerMcp')" dense><UiSwitch v-model="form.mcp" :label="t('gateway.offerMcp')" /></SettingRow>
    <SettingRow :title="t('gateway.leaked')" dense><UiButton size="s" @click="rotate">{{ t('gateway.rotate') }}</UiButton></SettingRow>
    <template v-if="newKey">
      <CopyRow :name="t('gateway.newKey')" :value="newKey" />
      <p class="tp-sub">{{ t('gateway.keyOnce') }}</p>
    </template>
    <template #footer><UiButton kind="primary" wide :disabled="!ready" @click="save">{{ t('common.save') }}</UiButton></template>
  </Sheet>
</template>

<style scoped>
.models {
  margin-top: 10px;
}

.names {
  display: grid;
  overflow-y: auto;
  max-height: 180px;
  padding: 4px 0;
}

label {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 32px;
  cursor: pointer;
}
</style>
