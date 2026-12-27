<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'
import SelectField from '@/shared/ui/SelectField.vue'

import type { Instance } from '../api'
import { SPACES, type Space } from '../state'

/** 从哪开始: an empty space, a copy of one, or the one the computer already has. */
const props = defineProps<{ tool: string; windows: readonly Instance[]; canCopy: boolean }>()
const space = defineModel<Space>('space', { required: true })
const copyFrom = defineModel<string>('copyFrom', { required: true })

const choices = computed(() => SPACES.filter((s) => s !== 'copy' || props.canCopy).map((value) => ({ value, label: t(`windows.space.${value}.name`) })))
/** Only one window at a time can use the original. */
const taken = computed(() => props.windows.find((w) => w.space === 'original'))
const hint = computed(() =>
  space.value === 'original' && taken.value ? t('windows.originalTaken', { name: taken.value.name }) : t(`windows.space.${space.value}.hint`),
)
const model = computed({ get: () => space.value, set: (value) => value && (space.value = value) })
const sources = computed(() => [
  { value: '', label: t('windows.copyOriginal', { tool: props.tool }) },
  ...props.windows.filter((w) => w.space !== 'original').map((w) => ({ value: w.id, label: w.name })),
])
</script>

<template>
  <div class="field">
    <span class="label">{{ t('windows.from') }}</span>
    <Segmented v-model="model" :options="choices" :label="t('windows.from')" fill />
    <p class="tp-sub" :class="{ 'tp-warn': space === 'original' && taken }">{{ hint }}</p>
  </div>
  <SelectField v-if="space === 'copy'" v-model="copyFrom" :label="t('windows.copyWhich')" :options="sources" />
</template>

<style scoped>
.field {
  display: grid;
  gap: 6px;
  margin-top: 14px;
}

.label {
  color: var(--tp-text-muted);
  font-size: 12.5px;
}
</style>
