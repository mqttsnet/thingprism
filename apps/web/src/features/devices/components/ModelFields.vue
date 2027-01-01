<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { Provider } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/** Which model a tool asks another service for: for the tool as a whole (CliSwitchSheet), or for one window. */
const props = defineProps<{ tool: Provider; known?: readonly string[]; error?: string | null }>()
const model = defineModel<string>('model', { required: true })
const small = defineModel<string>('small', { required: true })

const needed = computed(() => !!props.tool.cli_switch_needs_model)
/** Folded: left alone, small tasks go to the same model, which is right for most. */
const more = ref(!!small.value)
watch(small, (value) => value && (more.value = true))
</script>

<template>
  <TextField
    v-model="model"
    :label="t(needed ? 'devices.cli.model' : 'devices.cli.modelOptional')"
    :hint="needed ? undefined : t('devices.cli.modelHint')"
    :placeholder="known?.[0] ?? t('devices.cli.modelExample')"
    :suggestions="known"
    :error="error"
    mono
  />
  <template v-if="tool.cli_switch_small_model">
    <UiButton kind="link" :icon="more ? 'down' : 'next'" :aria-expanded="more" class="more" @click="more = !more">{{ t('devices.cli.smallModel') }}</UiButton>
    <TextField
      v-if="more"
      v-model="small"
      :label="t('devices.cli.smallModel')"
      hide-label
      :hint="t('devices.cli.smallModelHint')"
      :placeholder="model.trim() || t('devices.cli.modelExample')"
      :suggestions="known"
      mono
    />
  </template>
</template>

<style scoped>
.more {
  justify-self: start;
  margin-top: 8px;
}
</style>
