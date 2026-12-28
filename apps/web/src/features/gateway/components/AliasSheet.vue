<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useGatewayApi, useGatewayModels } from '../api'

/** 起个别名: applications keep one name while the model behind it changes. */
const props = defineProps<{ suggested: string }>()
const open = defineModel<boolean>('open', { required: true })
const models = useGatewayModels()
const api = useGatewayApi()

const name = ref('')
const target = ref('')
const real = computed(() => (models.data.value ?? []).filter((m) => !m.alias_of && m.enabled))
watch(open, (is) => {
  if (!is) return
  name.value = props.suggested
  target.value = real.value[0]?.name ?? ''
})

async function add() {
  if (!(await attempt(api.addAlias({ name: name.value.trim(), alias_of: target.value }), t('common.failed')))) return
  open.value = false
  toastDone(t('gateway.aliasAdded'))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('gateway.aliasTitle')" :description="t('gateway.aliasHint')">
    <form id="tp-alias" @submit.prevent="add">
      <TextField v-model="name" :label="t('gateway.aliasName')" :placeholder="t('gateway.aliasExample')" :hint="t('gateway.aliasStar')" autocomplete="off" autofocus />
      <SelectField v-model="target" :label="t('gateway.aliasFor')" :options="real.map((m) => ({ value: m.name, label: m.name }))" :empty="t('gateway.noModels')" />
    </form>
    <template #footer>
      <UiButton kind="primary" type="submit" form="tp-alias" wide :disabled="!name.trim() || !target">{{ t('common.add') }}</UiButton>
    </template>
  </Sheet>
</template>
