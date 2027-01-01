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

/** Models applications can ask for, whose key answers each, and which models stand in for it. */
defineProps<{ models: readonly GatewayModel[]; allModels: readonly GatewayModel[]; editable: boolean }>()
const { iconOf } = useMakers()
const actions = useGatewayActions()
const keyTest = useKeyTest()

const editingFallbacks = ref<GatewayModel | null>(null)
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
          <b class="tp-strong name"><Icon v-if="iconOf(model.maker)" :name="iconOf(model.maker)!" :size="16" />{{ model.name }}</b>
          <div v-if="model.alias_of" class="tp-sub">{{ t('gateway.aliasOf', { model: model.alias_of }) }}</div>
          <div v-else-if="isTyped(model)" class="tp-sub">{{ t('gateway.typed') }}</div>
          <div v-if="model.fallbacks?.length" class="tp-sub">
            {{ t('gateway.fallbackList', { list: model.fallbacks.join(' → ') }) }}
          </div>
        </td>
        <td><RouteSteps :steps="model.order.map((s) => ({ provider: s.provider, name: s.account_name }))" /></td>
        <td class="cell-actions">
          <div>
            <template v-if="editable">
              <RowOf :name="model.name">
                <IconButton
                  v-if="!model.name.endsWith('*')"
                  icon="radar"
                  :label="t('accounts.test.start')"
                  @click="keyTest.open({ kind: 'model', name: model.name })"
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
  <FallbackSheet v-model:target="editingFallbacks" :models="allModels" />
</template>

<style scoped>
.name {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.note {
  margin-top: 12px;
}
</style>
