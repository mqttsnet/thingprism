<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { GatewayModel } from '../api'
import { useGatewayActions } from '../useGatewayActions'
import RouteSteps from './RouteSteps.vue'

/** Models applications can ask for, whose key answers each, and names given to them here. */
defineProps<{ models: readonly GatewayModel[]; editable: boolean }>()
const actions = useGatewayActions()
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
        </td>
        <td><RouteSteps :steps="model.order.map((s) => ({ provider: s.provider, name: s.account_name }))" /></td>
        <td class="cell-actions">
          <div>
            <template v-if="editable">
              <IconButton v-if="model.order.length > 1" icon="swap" :label="t('gateway.reorder')" @click="actions.setFirst(model)" />
              <IconButton v-if="model.alias_of" icon="trash" :label="t('gateway.removeAlias')" @click="actions.removeAlias(model)" />
            </template>
            <UiSwitch :model-value="model.enabled" :label="model.name" :disabled="!editable" @update:model-value="(on) => actions.setModel(model, on)" />
          </div>
        </td>
      </tr>
    </tbody>
  </table>
  <p class="tp-sub note">{{ t('gateway.fallback') }}</p>
</template>

<style scoped>
.note {
  margin-top: 12px;
}
</style>
