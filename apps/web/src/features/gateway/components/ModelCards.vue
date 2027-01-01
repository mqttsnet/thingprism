<script setup lang="ts">
import { ref } from 'vue'

import { useKeyTest } from '@/features/accounts/keyTest'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import CardGrid from '@/shared/ui/card/CardGrid.vue'
import { facts, type CardModel } from '@/shared/ui/card/types'

import { isTyped, type GatewayModel } from '../api'
import { useMakers } from '../makers'
import { useGatewayActions } from '../useGatewayActions'
import FallbackSheet from './FallbackSheet.vue'

/** Models as cards: who answers, one after the other, which models stand in, and a switch. */
const props = defineProps<{ models: readonly GatewayModel[]; allModels: readonly GatewayModel[]; editable: boolean }>()
const actions = useGatewayActions()
const keyTest = useKeyTest()
const { iconOf, nameOf } = useMakers()
const { providerName, providerIcon } = useVendors()

const editingFallbacks = ref<GatewayModel | null>(null)

function card(model: GatewayModel): CardModel {
  const real = !model.name.endsWith('*')
  const names = model.order.map((step) => step.account_name || providerName(step.provider))
  return {
    id: model.name,
    icon: iconOf(model.maker) ?? 'chat',
    title: model.name,
    sub: model.alias_of ? t('gateway.aliasOf', { model: model.alias_of }) : isTyped(model) ? t('gateway.typed') : model.maker ? nameOf(model.maker) : undefined,
    toggle: { on: model.enabled, label: model.name, disabled: !props.editable, change: (on) => void actions.setModel(model, on) },
    blocks: [
      model.order.length
        ? { type: 'logos', items: model.order.map((step, n) => ({ key: `${n}`, icon: providerIcon(step.provider) ?? 'key', label: [names[n], step.model].filter(Boolean).join(' · ') })), text: names.slice(0, 2).join(' → ') + (names.length > 2 ? ' → …' : '') }
        : { type: 'note', text: t('gateway.card.nobody') },
      facts(!!model.fallbacks?.length && { icon: 'sliders', text: t('gateway.fallbackList', { list: model.fallbacks.join(' → ') }), title: model.fallbacks.join(' → ') }),
    ],
    state: { tone: model.enabled ? 'ok' : 'off', text: t(model.enabled ? 'gateway.card.on' : 'gateway.card.off') },
    tone: model.enabled ? undefined : 'off',
    actions: props.editable
      ? [
          real && { icon: 'radar', label: t('accounts.test.start'), press: () => keyTest.open({ kind: 'model', name: model.name }) },
          real && { icon: 'sliders', label: t('gateway.setFallbacks'), press: () => (editingFallbacks.value = model) },
          model.order.length > 1 && { icon: 'swap', label: t('gateway.reorder'), press: () => void actions.setFirst(model) },
          !!model.alias_of && { icon: 'trash', label: t('gateway.removeAlias'), press: () => void actions.removeAlias(model) },
        ]
      : [],
  }
}
</script>

<template>
  <CardGrid :items="models" :card="card" />
  <p class="tp-sub note">{{ t('gateway.fallback') }}</p>
  <FallbackSheet v-model:target="editingFallbacks" :models="allModels" />
</template>

<style scoped>
.note {
  padding: 0 2px 14px;
}
</style>
