<script setup lang="ts">
import { reactive, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { elapsedText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useGatewayApi, type GatewayModel, type GatewayModelTestOut } from '../api'
import { useGatewayActions } from '../useGatewayActions'
import FallbackSheet from './FallbackSheet.vue'
import RouteSteps from './RouteSteps.vue'

/** Card grid for gateway models: provider routing order, fallback chain, live latency probe and switch. */
defineProps<{ models: readonly GatewayModel[]; allModels: readonly GatewayModel[]; editable: boolean }>()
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
  <ul class="cards">
    <li v-for="model in models" :key="model.name" class="card" :class="{ off: !model.enabled }">
      <div class="head">
        <div class="title-block">
          <b class="tp-strong tp-ellipsis" :title="model.name">{{ model.name }}</b>
          <span v-if="model.alias_of" class="tp-sub tp-ellipsis sub">{{ t('gateway.aliasOf', { model: model.alias_of }) }}</span>
        </div>
        <UiSwitch
          :model-value="model.enabled"
          :label="model.name"
          :disabled="!editable"
          @update:model-value="(on) => actions.setModel(model, on)"
        />
      </div>

      <div class="route-box">
        <span class="tp-sub label">{{ t('gateway.column.order') }}</span>
        <RouteSteps :steps="model.order.map((s) => ({ provider: s.provider, name: s.account_name }))" />
      </div>

      <div v-if="model.fallbacks?.length" class="tp-sub fallback">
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

      <div v-if="editable" class="foot">
        <UiButton
          v-if="!model.name.endsWith('*')"
          size="s"
          icon="play"
          :loading="!!testing[model.name]"
          @click="runTest(model)"
        >
          {{ t('gateway.testShort') }}
        </UiButton>
        <UiButton v-if="!model.name.endsWith('*')" size="s" icon="sliders" @click="editingFallbacks = model">
          {{ t('gateway.fallbackShort') }}
        </UiButton>
        <span class="tp-spacer" />
        <IconButton v-if="model.order.length > 1" icon="swap" :label="t('gateway.reorder')" @click="actions.setFirst(model)" />
        <IconButton v-if="model.alias_of" icon="trash" :label="t('gateway.removeAlias')" @click="actions.removeAlias(model)" />
      </div>
    </li>
  </ul>
  <p class="tp-sub note">{{ t('gateway.fallback') }}</p>
  <FallbackSheet v-model:target="editingFallbacks" :models="allModels" />
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr));
  gap: 12px;
  padding: 6px 2px 6px;
}

.card {
  display: flex;
  flex-direction: column;
  gap: 11px;
  padding: 15px 16px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  transition: border-color 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 192px;
}

.card:hover {
  border-color: var(--tp-text-faint);
}

.card.off {
  background: color-mix(in srgb, var(--tp-surface) 92%, var(--tp-soft));
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.title-block {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.sub {
  font-size: 12px;
}

.route-box {
  display: grid;
  gap: 6px;
  padding: 9px 11px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.label {
  font-size: 11.5px;
}

.fallback {
  font-size: 12px;
}

.probe {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}

.foot {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--tp-border);
}

.note {
  margin-top: 10px;
}
</style>
