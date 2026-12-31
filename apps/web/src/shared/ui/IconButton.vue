<script setup lang="ts">
import Icon from './Icon.vue'
import { useRowName } from './row'

/** A button that is only an icon. `label` names it for screen readers and as a tooltip. */
withDefaults(
  defineProps<{
    icon: string
    label: string
    size?: number
    /** Set for a toggle: whether it is on. */
    pressed?: boolean
    /** Turns coral under the pointer: the main action of a row. */
    accent?: boolean
    loading?: boolean
    disabled?: boolean
  }>(),
  { size: 19, pressed: undefined },
)
const { named } = useRowName()
</script>

<template>
  <button
    type="button"
    :class="['icon-button', { accent }]"
    :aria-label="named(label)"
    :title="label"
    :aria-pressed="pressed"
    :aria-busy="loading || undefined"
    :disabled="disabled || loading"
  >
    <Icon :name="loading ? 'refresh' : icon" :size="size" :class="{ spin: loading }" />
  </button>
</template>

<style scoped>
.icon-button {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: var(--tp-radius-m);
  color: var(--tp-text-muted);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    color 0.16s,
    opacity 0.16s;
}

.icon-button:hover:not(:disabled),
.icon-button[aria-pressed='true'],
.icon-button[aria-expanded='true'] {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}

.icon-button:active:not(:disabled) {
  transform: scale(0.9);
  transition-duration: 0.06s;
}

.icon-button:disabled {
  opacity: 0.45;
}

.accent:hover:not(:disabled) {
  background: var(--tp-primary);
  color: var(--tp-on-primary);
}

.spin {
  animation: tp-spin 1s linear infinite;
}

/* A finger needs 44px; the drawn button stays small. */
@media (pointer: coarse) {
  .icon-button {
    position: relative;
  }

  .icon-button::after {
    content: '';
    position: absolute;
    inset: -5px;
  }
}
</style>
