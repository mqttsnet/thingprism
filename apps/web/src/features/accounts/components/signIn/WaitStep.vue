<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { useNow } from '@/shared/lib/useNow'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Halo from '@/shared/ui/Halo.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { SignIn } from '../../api'
import { remainingClock } from '../../signInForm'

/**
 * Waiting for official OAuth/browser authorization: always exposes the copyable authorization link,
 * live validity countdown, direct reopen button, and a one-click switch to manual callback paste.
 */
const props = defineProps<{
  signIn: SignIn
  icon: string
  title: string
  description?: string
  canPasteLink?: boolean
}>()
const emit = defineEmits<{ link: [] }>()

const now = useNow(1000)
const left = computed(() => remainingClock(props.signIn.expires_at, now.value))
</script>

<template>
  <Halo :icon="icon" state="running" :title="title" :description="description">
    <span v-if="left" class="tp-tag timer">{{ t('signIn.wait.expiresIn', { time: left }) }}</span>
    <div v-if="signIn.url" class="link-box">
      <CopyRow :name="t('signIn.link.address')" :value="signIn.url" />
      <div class="actions">
        <UiButton size="s" icon="open" @click="openExternal(signIn.url)">{{ t('signIn.wait.openHere') }}</UiButton>
        <UiButton v-if="canPasteLink" size="s" kind="link" icon="copy" @click="emit('link')">
          {{ t('signIn.wait.manualCallback') }}
        </UiButton>
      </div>
    </div>
  </Halo>
</template>

<style scoped>
.timer {
  font-family: var(--tp-mono);
  font-variant-numeric: tabular-nums;
}

.link-box {
  display: grid;
  gap: 8px;
  width: 100%;
  max-width: 440px;
  margin-top: 8px;
  text-align: left;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 6px 12px;
}
</style>
