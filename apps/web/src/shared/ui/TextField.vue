<script setup lang="ts">
import { computed, onMounted, ref, useId } from 'vue'

import { t } from '../i18n/text'
import IconButton from './IconButton.vue'

/**
 * A line (or, with `rows`, a box) of text with its label above and what is wrong with it below. The
 * slot is for one small button inside the line, at its end.
 */
defineOptions({ inheritAttrs: false })
const props = defineProps<{
  label: string
  hideLabel?: boolean
  placeholder?: string
  hint?: string
  error?: string | null
  type?: 'text' | 'email' | 'password' | 'url' | 'date' | 'datetime-local' | 'number'
  rows?: number
  mono?: boolean
  autofocus?: boolean
  autocomplete?: string
  /** A password that can be looked at. */
  reveal?: boolean
  /** Offered while typing; anything else can be typed as well. */
  suggestions?: readonly string[]
}>()
const model = defineModel<string>({ required: true })
/** Vue turns what is typed into a number field into a number; it stays text here, and may be empty. */
const typed = computed({ get: () => model.value, set: (value: string | number) => (model.value = String(value)) })

const id = useId()
const input = ref<HTMLInputElement | HTMLTextAreaElement | null>(null)
// Not `autofocus`: browsers honour that only while the page loads.
onMounted(() => props.autofocus && input.value?.focus({ preventScroll: true }))
const shown = ref(false)
defineExpose({ focus: () => input.value?.focus() })
</script>

<template>
  <div class="field">
    <label :for="id" :class="{ 'tp-visually-hidden': hideLabel }">{{ label }}</label>
    <textarea
      v-if="rows"
      :id="id"
      ref="input"
      v-model="model"
      v-bind="$attrs"
      :class="{ mono, bad: error }"
      :rows="rows"
      :placeholder="placeholder"
      :aria-invalid="!!error || undefined"
      :aria-describedby="error || hint ? `${id}-note` : undefined"
      :data-autofocus="autofocus || undefined"
      spellcheck="false"
    />
    <div v-else class="line">
      <input
        :id="id"
        ref="input"
        v-model="typed"
        v-bind="$attrs"
        :class="{ mono, bad: error, short: $slots.default || reveal }"
        :type="shown ? 'text' : (type ?? 'text')"
        :placeholder="placeholder"
        :autocomplete="autocomplete ?? 'off'"
        :aria-invalid="!!error || undefined"
        :aria-describedby="error || hint ? `${id}-note` : undefined"
        :data-autofocus="autofocus || undefined"
        :list="suggestions?.length ? `${id}-list` : undefined"
        spellcheck="false"
      />
      <datalist v-if="suggestions?.length" :id="`${id}-list`">
        <option v-for="each in suggestions" :key="each" :value="each" />
      </datalist>
      <span v-if="$slots.default || reveal" class="inside">
        <slot>
          <IconButton :icon="shown ? 'eye' : 'eyeoff'" :label="t('common.showPassword')" :pressed="shown" @click="shown = !shown" />
        </slot>
      </span>
    </div>
    <p v-if="error || hint" :id="`${id}-note`" class="tp-sub" :class="{ 'tp-warn': error }" :role="error ? 'alert' : undefined">
      {{ error || hint }}
    </p>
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

input,
textarea {
  width: 100%;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  transition:
    border-color 0.16s,
    background-color 0.16s,
    box-shadow 0.16s;
}

input:hover:not(:focus),
textarea:hover:not(:focus) {
  border-color: var(--tp-text-faint);
}

input {
  height: 42px;
  padding: 0 13px;
}


.line {
  position: relative;
}

.short {
  padding-right: 48px;
}

.inside {
  position: absolute;
  top: 5px;
  right: 5px;
}

textarea {
  padding: 11px 13px;
  line-height: 1.6;
  resize: vertical;
}

.mono {
  font-family: var(--tp-mono);
  font-size: 13px;
}

::placeholder {
  color: var(--tp-text-faint);
}

input:focus,
textarea:focus {
  border-color: var(--tp-focus);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--tp-focus) 24%, transparent);
  background: var(--tp-surface);
  outline: none;
}

.bad {
  border-color: var(--tp-warning);
}

p {
  margin-top: 6px;
  font-size: 12.5px;
  line-height: 1.45;
}
</style>
