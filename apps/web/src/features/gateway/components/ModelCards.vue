<script setup lang="ts">
import { ref } from 'vue'

import { useKeyTest } from '@/features/accounts/keyTest'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { isTyped, type GatewayModel } from '../api'
import { useMakers } from '../makers'
import { useGatewayActions } from '../useGatewayActions'
import FallbackSheet from './FallbackSheet.vue'
import RouteSteps from './RouteSteps.vue'

/** Card grid for gateway models: provider routing order, models that stand in for it, and a switch. */
defineProps<{ models: readonly GatewayModel[]; allModels: readonly GatewayModel[]; editable: boolean }>()
const actions = useGatewayActions()
const keyTest = useKeyTest()
const { iconOf } = useMakers()

const editingFallbacks = ref<GatewayModel | null>(null)
</script>

<template>
  <ul class="cards">
    <li v-for="model in models" :key="model.name" class="card" :class="{ off: !model.enabled }">
      <div class="head">
        <Icon v-if="iconOf(model.maker)" :name="iconOf(model.maker)!" :size="20" class="maker" />
        <div class="title-block">
          <b class="tp-strong tp-ellipsis" :title="model.name">{{ model.name }}</b>
          <span v-if="model.alias_of" class="tp-sub tp-ellipsis sub">{{ t('gateway.aliasOf', { model: model.alias_of }) }}</span>
          <span v-else-if="isTyped(model)" class="tp-sub sub">{{ t('gateway.typed') }}</span>
        </div>
        <UiSwitch
          :model-value="model.enabled"
          :label="model.name"
          :disabled="!editable"
          @update:model-value="(on) => actions.setModel(model, on)"
        />
      </div>

      <RouteSteps :steps="model.order.map((s) => ({ provider: s.provider, name: s.account_name }))" />

      <div v-if="model.fallbacks?.length" class="tp-sub fallback">
        {{ t('gateway.fallbackList', { list: model.fallbacks.join(' → ') }) }}
      </div>

      <div v-if="editable" class="foot">
        <RowOf :name="model.name">
          <template v-if="!model.name.endsWith('*')">
            <IconButton icon="radar" :label="t('accounts.test.start')" @click="keyTest.open({ kind: 'model', name: model.name })" />
            <IconButton icon="sliders" :label="t('gateway.setFallbacks')" @click="editingFallbacks = model" />
          </template>
          <IconButton v-if="model.order.length > 1" icon="swap" :label="t('gateway.reorder')" @click="actions.setFirst(model)" />
          <IconButton v-if="model.alias_of" icon="trash" :label="t('gateway.removeAlias')" @click="actions.removeAlias(model)" />
        </RowOf>
      </div>
    </li>
  </ul>
  <p class="tp-sub note">{{ t('gateway.fallback') }}</p>
  <FallbackSheet v-model:target="editingFallbacks" :models="allModels" />
</template>

<style scoped>
.maker {
  flex: none;
}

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
  contain-intrinsic-size: auto 130px;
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

.fallback {
  font-size: 12px;
}

.foot {
  display: flex;
  align-items: center;
  gap: 2px;
  margin: auto 0 -2px -8px;
}

.note {
  margin-top: 10px;
}
</style>
