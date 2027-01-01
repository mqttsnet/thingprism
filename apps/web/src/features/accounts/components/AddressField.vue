<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'
import TextField from '@/shared/ui/TextField.vue'

import { addressOf } from '../signInForm'
import type { Provider } from '../vendors'

/** Where a key is sent: the service's own address is there already, and can be changed and brought back. */
const props = defineProps<{ provider: Pick<Provider, 'needs_base_url' | 'default_base_url'> }>()
const model = defineModel<string>({ required: true })

const own = computed(() => props.provider.default_base_url ?? '')
const changed = computed(() => !!own.value && !!addressOf(model.value, { needs_base_url: false, default_base_url: own.value }))
const hint = computed(() => t(own.value && !changed.value && !props.provider.needs_base_url ? 'signIn.addressOwn' : 'signIn.addressOther'))
</script>

<template>
  <TextField v-model="model" :label="t('signIn.address')" :hint="hint" :placeholder="own || t('signIn.addressExample')" type="url" mono>
    <template v-if="changed" #default><IconButton icon="back" :label="t('signIn.addressRestore')" @click="model = own" /></template>
  </TextField>
</template>
