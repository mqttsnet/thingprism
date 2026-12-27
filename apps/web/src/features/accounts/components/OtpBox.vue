<script setup lang="ts">
import { computed, onScopeDispose, ref } from 'vue'

import { t } from '@/shared/i18n/text'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account } from '../api'
import { useOtp } from '../useOtp'

/** The current one-time code of an account, hidden until it is asked for, with the time it has left. */
const props = defineProps<{ account: Account }>()

const PERIOD = 30
/** A shown code hides again after this many seconds without a use. */
const SHOWN_FOR = 60

const otp = useOtp()
const code = ref<string | null>(null)
const left = ref(0)
let hideAt = 0

const text = computed(() => (code.value ? code.value.replace(/^(\d{3})(\d+)$/, '$1 $2') : '••• •••'))

async function show() {
  const current = await otp.read(props.account)
  if (!current) return
  code.value = current.code
  left.value = current.seconds_left
  hideAt = Date.now() + SHOWN_FOR * 1000
}

const timer = setInterval(() => {
  if (!code.value) return
  left.value -= 1
  if (left.value > 0) return
  code.value = null
  // A new period, a new code, as long as somebody is still looking.
  if (Date.now() < hideAt) void show()
}, 1000)
onScopeDispose(() => clearInterval(timer))
</script>

<template>
  <div class="otp">
    <i class="ring" :style="{ '--left': `${(left / PERIOD) * 100}%` }" :title="code ? t('accounts.otp.secondsLeft', { count: left }) : undefined" />
    <b data-testid="otp-code">{{ text }}</b>
    <UiButton v-if="code" size="s" icon="copy" @click="otp.copy(account)">{{ t('common.copy') }}</UiButton>
    <UiButton v-else size="s" icon="finger" @click="show">{{ t('accounts.otp.show') }}</UiButton>
  </div>
</template>

<style scoped>
.otp {
  --tp-inset: var(--tp-surface);

  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 6px;
  padding: 8px 8px 8px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

b {
  flex: 1;
  font-size: 20px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.06em;
}

.ring {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: conic-gradient(var(--tp-secondary) var(--left), var(--tp-track) 0);
  mask: radial-gradient(circle, transparent 5px, #000 5.5px);
}
</style>
