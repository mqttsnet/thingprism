<script setup lang="ts">
import { reactive, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { elapsedText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useGatewayApi, type GatewayModel, type GatewayModelTestOut } from '../api'
import { useGatewayActions } from '../useGatewayActions'
import FallbackSheet from './FallbackSheet.vue'
import RouteSteps from './RouteSteps.vue'

/** Models applications can ask for, whose key answers each, cross-model fallbacks and live probe. */
defineProps<{ models: readonly GatewayModel[]; editable: boolean }>()
const api = useGatewayApi()
const actions = useGatewayActions()

const editingFallbacks = ref<GatewayModel | null>(null)
const testing = reactive<Record<string, boolean>>({})
const results = reactive<Record<string, GatewayModelTestOut>>({})

async function runTest(model: GatewayModel) {
  testing[model.name] = true
  const answer = await attempt(api.testModel({ model: model.name }), t('common.failed'))
  testing[model.name] = false
  if (answer) results[model.name] = answer.value
}
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th>{{ t('gateway.column.model') }}</th>
        <th>{{ t('gateway.column.order') }}</th>
        <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="model in models" :key="model.name">
        <td>
          <b class="tp-strong">{{ model.name }}</b>
          <div v-if="model.alias_of" class="tp-sub">{{ t('gateway.aliasOf', { model: model.alias_of }) }}</div>
          <div v-if="model.fallbacks?.length" class="tp-sub">
            {{ t('gateway.fallbackList', { list: model.fallbacks.join(' → ') }) }}
          </div>
          <div v-if="results[model.name]" class="probe tp-sub">
            <StatusDot :tone="results[model.name]!.ok ? 'ok' : 'error'" />
            <span v-if="results[model.name]!.ok" class="tp-number">
              {{
                t('gateway.probeOk', {
                  ms: elapsedText(results[model.name]!.latency_ms),
                  account: results[model.name]!.account_name || results[model.name]!.provider,
                })
              }}
            </span>
            <span v-else class="tp-warn">
              {{
                reasonText(results[model.name]!.error) ||
                  t('gateway.requestFailed', { status: results[model.name]!.status })
              }}
            </span>
          </div>
        </td>
        <td><RouteSteps :steps="model.order.map((s) => ({ provider: s.provider, name: s.account_name }))" /></td>
        <td class="cell-actions">
          <div>
            <template v-if="editable">
              <RowOf :name="model.name">
                <IconButton
                  v-if="!model.name.endsWith('*')"
                  icon="play"
                  :label="t('gateway.testModel')"
                  :loading="!!testing[model.name]"
                  @click="runTest(model)"
                />
                <IconButton
                  v-if="!model.name.endsWith('*')"
                  icon="sliders"
                  :label="t('gateway.setFallbacks')"
                  @click="editingFallbacks = model"
                />
                <IconButton v-if="model.order.length > 1" icon="swap" :label="t('gateway.reorder')" @click="actions.setFirst(model)" />
                <IconButton v-if="model.alias_of" icon="trash" :label="t('gateway.removeAlias')" @click="actions.removeAlias(model)" />
              </RowOf>
            </template>
            <UiSwitch :model-value="model.enabled" :label="model.name" :disabled="!editable" @update:model-value="(on) => actions.setModel(model, on)" />
          </div>
        </td>
      </tr>
    </tbody>
  </table>
  <p class="tp-sub note">{{ t('gateway.fallback') }}</p>
  <FallbackSheet v-model:target="editingFallbacks" :models="models" />
</template>

<style scoped>
.probe {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
}

.note {
  margin-top: 12px;
}
</style>
