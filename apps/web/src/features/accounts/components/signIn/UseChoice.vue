<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import { toastInfo } from '@/shared/ui/toast'

import { toggleUse, type SignInForm } from '../../signInForm'
import type { VendorInfo } from '../../vendors'

/** 用来做什么: work, chat or both. Both are two sign-ins, which is said before they start. */
defineProps<{ vendor: VendorInfo }>()
const uses = defineModel<SignInForm['uses']>({ required: true })

const CHOICES = [
  { use: 'work', icon: 'run', label: 'signIn.useWork' },
  { use: 'chat', icon: 'chat', label: 'signIn.useChat' },
] as const

function toggle(use: 'work' | 'chat') {
  const next = toggleUse(uses.value, use)
  if (next) uses.value = next
  else toastInfo(t('signIn.oneUse'))
}
</script>

<template>
  <div class="field">
    <span class="question">{{ t('signIn.purpose') }}</span>
    <div class="uses" role="group" :aria-label="t('signIn.purpose')">
      <button v-for="c in CHOICES" :key="c.use" type="button" role="checkbox" :aria-checked="uses[c.use]" @click="toggle(c.use)">
        <Icon :name="c.icon" :size="18" />
        <span class="words">
          <b>{{ t(c.label) }}</b>
          <span class="tp-sub">{{ vendor[c.use]?.name }}</span>
        </span>
        <Icon v-if="uses[c.use]" name="check" :size="16" />
      </button>
    </div>
    <p v-if="uses.work && uses.chat" class="tp-sub">{{ t('signIn.both', { tool: vendor.work?.name ?? '' }) }}</p>
  </div>
</template>

<style scoped>
.field {
  display: grid;
  gap: 7px;
  margin-top: 14px;
}

.question {
  color: var(--tp-text-muted);
  font-size: 13px;
}

.uses {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

button {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 52px;
  padding: 8px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  box-shadow: inset 0 0 0 1.5px transparent;
  text-align: left;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    box-shadow 0.16s,
    background-color 0.16s;
}

button:active {
  transform: scale(0.98);
  transition-duration: 0.06s;
}

button[aria-checked='true'] {
  background: none;
  box-shadow: inset 0 0 0 1.5px var(--tp-text);
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}
</style>
