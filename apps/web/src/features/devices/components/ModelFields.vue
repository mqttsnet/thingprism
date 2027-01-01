<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { Provider } from '@/features/accounts/vendors'
import ModelPicker from '@/features/gateway/components/ModelPicker.vue'
import type { ModelChoice } from '@/features/gateway/models'
import { vendor } from '@/providers/registry'
import { t } from '@/shared/i18n/text'
import UiButton from '@/shared/ui/UiButton.vue'

/** Which model a tool asks another service for: for the tool as a whole (CliSwitchSheet), or for one window. */
const props = withDefaults(defineProps<{ tool: Provider; known?: readonly ModelChoice[]; error?: string | null; /** There is no account behind it yet, so nobody can say which models there are. */ nobody?: boolean }>(), { known: () => [], error: null })
const model = defineModel<string>('model', { required: true })
const small = defineModel<string>('small', { required: true })

const first = computed(() => vendor(props.tool.id).maker ?? props.tool.vendor_id)
const needed = computed(() => !!props.tool.cli_switch_needs_model)
/** Folded: left alone, small tasks go to the same model, which is right for most. */
const more = ref(!!small.value)
watch(small, (value) => value && (more.value = true))
</script>

<template>
  <p v-if="nobody" class="tp-sub tp-warn nobody">{{ t('devices.cli.poolEmpty') }}</p>
  <ModelPicker
    v-if="!nobody"
    v-model="model"
    :models="known"
    :first="first"
    :label="t(needed ? 'devices.cli.model' : 'devices.cli.modelOptional')"
    :hint="needed ? undefined : t('devices.cli.modelHint')"
    :placeholder="known.length ? undefined : t('devices.cli.modelExample')"
    :error="error"
    :optional="!needed"
    free
  />
  <template v-if="tool.cli_switch_small_model && !nobody">
    <UiButton kind="link" :icon="more ? 'down' : 'next'" :aria-expanded="more" class="more" @click="more = !more">{{ t('devices.cli.smallModel') }}</UiButton>
    <ModelPicker
      v-if="more"
      v-model="small"
      :models="known"
      :first="first"
      :label="t('devices.cli.smallModel')"
      hide-label
      :hint="t('devices.cli.smallModelHint')"
      :placeholder="model.trim() || t('devices.cli.modelExample')"
      optional
      free
    />
  </template>
</template>

<style scoped>
.nobody {
  margin-top: 10px;
}

.more {
  justify-self: start;
  margin-top: 8px;
}
</style>
