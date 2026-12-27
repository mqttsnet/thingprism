<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { openExternal } from '@/shared/lib/openExternal'
import Halo from '@/shared/ui/Halo.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { SignIn } from '../../api'

/** A short code to type on the vendor's page, on any device. It goes on by itself afterwards. */
const props = defineProps<{ signIn: SignIn; icon: string }>()

async function copy() {
  if (await copyText(props.signIn.user_code ?? '')) toastDone(t('ui.copied', { name: t('signIn.deviceCode.name') }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <Halo :icon="icon" state="running" :title="t('signIn.deviceCode.title')">
    <output>{{ signIn.user_code }}</output>
    <p class="tp-sub">{{ t('signIn.deviceCode.hint') }}</p>
    <div class="actions">
      <UiButton icon="copy" @click="copy">{{ t('common.copy') }}</UiButton>
      <UiButton v-if="signIn.url" icon="open" @click="openExternal(signIn.url)">{{ t('signIn.deviceCode.openSite') }}</UiButton>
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

.actions {
  display: flex;
  gap: 8px;
  margin-top: 6px;
}
</style>
