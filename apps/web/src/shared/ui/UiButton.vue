<script setup lang="ts">
import { t } from '../i18n/text'
import Icon from './Icon.vue'
import { useRowName } from './row'

/**
 * A button with words. `primary` is the one coloured action of a page; `soft` everything beside it;
 * `ink` the answer inside a notice; `link` a quiet action in running text.
 */
withDefaults(
  defineProps<{
    kind?: 'primary' | 'soft' | 'ink' | 'link'
    icon?: string
    size?: 's' | 'm'
    /** Fills the width and is a little taller: the action at the foot of a sheet. */
    wide?: boolean
    loading?: boolean
    disabled?: boolean
    type?: 'button' | 'submit'
  }>(),
  { kind: 'soft', icon: undefined, size: 'm', type: 'button' },
)
const { row } = useRowName()
</script>

<template>
  <button :type="type" :class="['button', kind, size, { wide }]" :disabled="disabled || loading" :aria-busy="loading || undefined">
    <Icon v-if="loading" name="refresh" :size="16" class="spin" />
    <Icon v-else-if="icon" :name="icon" :size="16" />
    <span><slot /><span v-if="row" class="tp-visually-hidden">{{ t('ui.rowName', { name: row }) }}</span></span>
  </button>
</template>

<style scoped>
.button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  gap: 7px;
  height: 38px;
  padding: 0 14px;
  border-radius: var(--tp-radius);
  white-space: nowrap;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    color 0.16s,
    opacity 0.16s;
}

/* Feedback comes with the press, not with the release. */
.button:active:not(:disabled) {
  transform: scale(0.965);
  transition-duration: 0.06s;
}

.button:disabled {
  opacity: 0.45;
}

.button[aria-busy='true'] {
  opacity: 0.75;
}

.s {
  height: 32px;
}

.primary {
  padding: 0 16px;
  background: var(--tp-primary);
  color: var(--tp-on-primary);
  font-weight: 600;
}

.primary:hover:not(:disabled) {
  background: var(--tp-primary-hover);
}

.soft {
  background: var(--tp-inset, var(--tp-soft));
}

.soft:hover:not(:disabled) {
  background: var(--tp-soft-strong);
}

.ink {
  background: var(--tp-text);
  color: var(--tp-surface);
}

.link {
  height: auto;
  padding: 0;
  gap: 5px;
  color: var(--tp-text-muted);
  font-size: 13px;
}

.link:hover:not(:disabled) {
  color: var(--tp-text);
}

.wide {
  width: 100%;
  height: 42px;
}

.spin {
  animation: tp-spin 1s linear infinite;
}
</style>
