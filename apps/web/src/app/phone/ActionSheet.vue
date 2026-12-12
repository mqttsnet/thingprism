<script setup lang="ts">
import { onBeforeUnmount, watch, type Component } from 'vue'

/**
 * An iOS action sheet: choices slide up from the bottom of the screen, with 取消 apart from them.
 * Tapping outside or pressing Esc closes it.
 */
export interface SheetOption {
  key: string
  label: string
  icon?: Component
  /** Shown in red: the choice deletes or signs out. */
  destructive?: boolean
}

defineProps<{ title?: string; message?: string; options: SheetOption[] }>()
const emit = defineEmits<{ select: [key: string] }>()
const show = defineModel<boolean>('show', { required: true })

function choose(key: string) {
  show.value = false
  emit('select', key)
}

function onKey(event: KeyboardEvent) {
  if (event.key === 'Escape') show.value = false
}

watch(show, (open) => {
  if (open) globalThis.addEventListener('keydown', onKey)
  else globalThis.removeEventListener('keydown', onKey)
})
onBeforeUnmount(() => globalThis.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <Transition name="sheet-fade">
      <div v-if="show" class="sheet-mask" @click="show = false" />
    </Transition>
    <Transition name="sheet-slide">
      <div v-if="show" class="sheet" role="dialog" :aria-label="title ?? '操作'">
        <div class="sheet-group">
          <header v-if="title || message" class="sheet-head">
            <strong v-if="title">{{ title }}</strong>
            <span v-if="message">{{ message }}</span>
          </header>
          <button
            v-for="option in options"
            :key="option.key"
            type="button"
            class="sheet-option"
            :class="{ destructive: option.destructive, 'with-icon': option.icon }"
            @click="choose(option.key)"
          >
            <component :is="option.icon" v-if="option.icon" :size="22" stroke="1.7" class="sheet-icon" />
            <span>{{ option.label }}</span>
          </button>
        </div>
        <button type="button" class="sheet-group sheet-cancel" @click="show = false">取消</button>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.sheet-mask {
  position: fixed;
  inset: 0;
  z-index: 2000;
  background: rgba(0, 0, 0, 0.35);
}

.sheet {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 2001;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 560px;
  margin: 0 auto;
  padding: 0 8px calc(8px + env(safe-area-inset-bottom));
}

.sheet-group {
  overflow: hidden;
  border-radius: 14px;
  background: var(--tp-surface);
}

.sheet-head {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 14px 16px;
  text-align: center;
  font-size: 13px;
  color: var(--tp-text-muted);
  border-bottom: 0.5px solid var(--tp-border);
}

.sheet-head strong {
  font-weight: 600;
}

.sheet-option,
.sheet-cancel {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  width: 100%;
  min-height: 56px;
  padding: 0 20px;
  border: 0;
  background: transparent;
  color: var(--tp-primary);
  font: inherit;
  font-size: 18px;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}

.sheet-option + .sheet-option {
  border-top: 0.5px solid var(--tp-border);
}

.sheet-option.with-icon {
  justify-content: flex-start;
  color: var(--tp-text);
  font-size: 17px;
}

.sheet-icon {
  flex: none;
  color: var(--tp-primary);
}

.sheet-option:active,
.sheet-cancel:active {
  background: var(--tp-page);
}

.sheet-option.destructive {
  color: var(--tp-error);
}

.sheet-cancel {
  background: var(--tp-surface);
  font-weight: 600;
}

.sheet-fade-enter-active,
.sheet-fade-leave-active {
  transition: opacity 0.25s ease;
}

.sheet-fade-enter-from,
.sheet-fade-leave-to {
  opacity: 0;
}

.sheet-slide-enter-active,
.sheet-slide-leave-active {
  transition: transform 0.3s cubic-bezier(0.32, 0.72, 0, 1);
}

.sheet-slide-enter-from,
.sheet-slide-leave-to {
  transform: translateY(100%);
}
</style>
