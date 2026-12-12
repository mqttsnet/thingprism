<script setup lang="ts">
import { NSelect } from 'naive-ui'
import { computed } from 'vue'

import type { ModelChoice } from '../api'
import { matchModel, modelOptions } from '../modelChoices'

/**
 * Pick one model among every model of every service members may use (`AIStatus.choices`). Services can
 * offer hundreds of models, so the list is searchable (model or service name) and grouped by service.
 * The value is `choiceKey(choice)`; with `workspaceDefault`, `''` means the workspace default.
 */
const props = defineProps<{
  choices: ModelChoice[]
  value: string | null
  workspaceDefault?: string
  size?: 'tiny' | 'small' | 'medium' | 'large'
  ariaLabel?: string
}>()
const emit = defineEmits<{ 'update:value': [value: string] }>()

const options = computed(() => modelOptions(props.choices, props.workspaceDefault))
</script>

<template>
  <NSelect
    :value="value"
    :options="options"
    :size="size"
    filterable
    :filter="matchModel"
    :consistent-menu-width="false"
    :aria-label="ariaLabel ?? '模型'"
    placeholder="搜索模型或服务"
    @update:value="(v: string) => emit('update:value', v)"
  >
    <template v-if="$slots.arrow" #arrow><slot name="arrow" /></template>
  </NSelect>
</template>
