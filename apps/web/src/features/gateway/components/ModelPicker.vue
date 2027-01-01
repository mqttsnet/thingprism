<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Popover from '@/shared/ui/Popover.vue'
import TextField from '@/shared/ui/TextField.vue'

import { useMakers } from '../makers'
import { withRecent, type ModelChoice } from '../models'
import ModelList from './ModelList.vue'

/** One model, in a form: a field that opens the list. Where no service gives a list, a name is typed. */
defineOptions({ inheritAttrs: false })
const props = defineProps<{
  label: string
  models: readonly ModelChoice[]
  hideLabel?: boolean
  hint?: string
  error?: string | null
  placeholder?: string
  /** Any name can be given, also one the list does not have. */
  free?: boolean
  /** The maker whose models come first: that of the tool they are for. */
  first?: string | null
  /** It can be left empty again. */
  optional?: boolean
  disabled?: boolean
}>()
const model = defineModel<string>({ required: true })

const preferences = usePreferences()
const { iconOf } = useMakers()
const id = useId()
const open = ref(false)
const field = ref<HTMLButtonElement | null>(null)
const list = ref<InstanceType<typeof ModelList> | null>(null)
/** The search and the makers stay where they are, so the list takes what is left beside the field. */
const room = ref('')
const ABOVE_THE_LIST = 190
/** On a phone the keyboard would cover half of the list; who wants to type presses the field. */
const types = ref(true)
const icon = computed(() => iconOf(props.models.find((one) => one.name === model.value)?.maker))
watch(open, async (is) => {
  if (!is) return
  types.value = !matchMedia('(pointer: coarse)').matches
  const at = field.value?.getBoundingClientRect()
  if (at) room.value = `${Math.min(360, Math.max(150, Math.max(at.top, innerHeight - at.bottom) - ABOVE_THE_LIST))}px`
  await nextTick()
  list.value?.begin()
})

function choose(name: string) {
  model.value = name
  preferences.recentModels = withRecent(preferences.recentModels, name)
  open.value = false
}
</script>

<template>
  <TextField v-if="!models.length && free" v-model="model" v-bind="{ label, hideLabel, hint, error, placeholder }" mono />
  <div v-else class="field">
    <label :for="id" :class="{ 'tp-visually-hidden': hideLabel }">{{ label }}</label>
    <div class="line">
      <button
        :id="id"
        ref="field"
        v-bind="$attrs"
        type="button"
        class="value"
        :class="{ bad: error, empty: !model, open, short: optional && model }"
        :disabled="disabled || !models.length"
        aria-haspopup="dialog"
        :aria-expanded="open"
        :aria-describedby="error || hint ? `${id}-note` : undefined"
        @click="open = true"
        @keydown.down.prevent="open = true"
      >
        <Icon v-if="icon" :name="icon" :size="17" />
        <span class="tp-ellipsis" :title="model || undefined">{{ model || (models.length ? placeholder : t('gateway.noModels')) || t('gateway.pick.choose') }}</span>
        <Icon name="down" :size="14" class="arrow" />
      </button>
      <IconButton v-if="optional && model && !disabled" icon="x" :label="t('gateway.pick.clear')" class="clear" @click="model = ''" />
    </div>
    <p v-if="error || hint" :id="`${id}-note`" class="tp-sub" :class="{ 'tp-warn': error }" :role="error ? 'alert' : undefined">{{ error || hint }}</p>
    <Popover v-model:open="open" :anchor="field" :label="label" :width="480">
      <ModelList ref="list" :models="models" :label="label" :chosen="model" :first="first" :free="free" recent :focused="types" :style="{ '--tp-models-height': room }" @choose="choose" />
    </Popover>
  </div>
</template>

<style scoped>
.field {
  margin-top: 14px;
}

label {
  display: block;
  margin-bottom: 6px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  font-weight: 550;
}

.line {
  position: relative;
}

.value {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  height: 42px;
  padding: 0 13px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font-family: var(--tp-mono);
  font-size: 13px;
  text-align: left;
  transition: border-color 0.16s;
}

.value:hover:not(:disabled),
.value.open {
  border-color: var(--tp-text-faint);
}

.value.empty {
  color: var(--tp-text-faint);
}

.value.bad {
  border-color: var(--tp-warning);
}

.value:disabled {
  opacity: 0.6;
}

.value.short {
  padding-right: 48px;
}

.value.short .arrow {
  display: none;
}

.arrow {
  flex: none;
  margin-left: auto;
  color: var(--tp-text-faint);
}

.clear {
  position: absolute;
  top: 5px;
  right: 5px;
}

p {
  margin-top: 6px;
}
</style>
