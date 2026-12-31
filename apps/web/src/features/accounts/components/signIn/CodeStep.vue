<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { openExternal } from '@/shared/lib/openExternal'
import { useNow } from '@/shared/lib/useNow'
import Halo from '@/shared/ui/Halo.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { SignIn } from '../../api'
import { remainingClock } from '../../signInForm'

/** A short code to type on the vendor's page, on any device. Supports one-click copy + open site. */
const props = defineProps<{ signIn: SignIn; icon: string }>()
const now = useNow(1000)
const left = computed(() => remainingClock(props.signIn.expires_at, now.value))

async function copy() {
  if (await copyText(props.signIn.user_code ?? '')) toastDone(t('ui.copied', { name: t('signIn.deviceCode.name') }))
  else toastError(t('ui.copyBlocked'))
}

async function copyAndOpen() {
  await copy()
  if (props.signIn.url) openExternal(props.signIn.url)
}
</script>

<template>
  <Halo :icon="icon" state="running" :title="t('signIn.deviceCode.title')">
    <output>{{ signIn.user_code }}</output>
    <span v-if="left" class="tp-tag timer">{{ t('signIn.wait.expiresIn', { time: left }) }}</span>
    <p class="tp-sub">{{ t('signIn.deviceCode.hint') }}</p>
    <div class="actions">
      <UiButton v-if="signIn.url" kind="primary" icon="open" @click="copyAndOpen">{{ t('signIn.deviceCode.copyAndOpen') }}</UiButton>
      <UiButton icon="copy" @click="copy">{{ t('common.copy') }}</UiButton>
    </div>
  </Halo>
</template>

<style scoped>
output {
  font-size: 32px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.08em;
  user-select: all;
}

.timer {
  font-family: var(--tp-mono);
  font-variant-numeric: tabular-nums;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 6px;
}
</style>
