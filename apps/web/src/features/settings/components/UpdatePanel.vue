<script setup lang="ts">
import { computed, watch } from 'vue'

import { BUILD_VERSION } from '@/app/about'
import BrandLogo from '@/app/BrandLogo.vue'
import { useDesktopUpdater } from '@/app/updates/desktopUpdater'
import { useUpdates } from '@/app/updates/useUpdates'
import { updateView } from '@/app/updates/view'
import { attempt } from '@/shared/api/attempt'
import { hasText, t } from '@/shared/i18n/text'
import Meter from '@/shared/ui/Meter.vue'
import { toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import UpdateDetails from './UpdateDetails.vue'

/** Which version this is, whether there is a newer one, and the button that goes on from there. */
const updates = useUpdates()
const desktop = useDesktopUpdater()
const view = computed(() => updateView(updates.status.value, desktop.state.value, updates.check.isPending.value))

// The app finds out by itself whether it can install what the server found.
watch(
  () => (updates.available.value ? updates.status.value?.latest?.version : undefined),
  (version) => version && void desktop.prepare(version),
  { immediate: true },
)

const errorText = (code: string, text: string) => (hasText(`updates.error.${code}`) ? t(`updates.error.${code}`) : text)
const line = computed(() => {
  const v = view.value
  switch (v.is) {
    case 'unknown':
      return ''
    case 'failed':
      return errorText(v.code, v.text)
    case 'available':
      return t('updates.available', { version: v.version })
    case 'loading':
      return v.percent === null ? t('updates.loading') : t('updates.loadingPercent', { percent: v.percent })
    default:
      return t(`updates.${v.is}`)
  }
})
const problem = computed(() => {
  const error = desktop.state.value?.error
  return error ? t('updates.desktop.failed', { step: t(`updates.desktop.stage.${error.stage}`), message: error.message }) : ''
})

const checkNow = () => void attempt(updates.check.mutateAsync(), t('updates.checkFailed'))
async function install() {
  await desktop.install()
  // Only reached when it failed: the present version runs on.
  if (problem.value) toastError(problem.value)
}
</script>

<template>
  <div class="panel" data-testid="about-version">
    <BrandLogo mark-only :height="60" />
    <span class="words">
      <h2>ThingPrism</h2>
      <span class="tp-sub" role="status">{{ [updates.status.value?.current_version ?? BUILD_VERSION, line].filter(Boolean).join(' · ') }}</span>
    </span>
    <template v-if="updates.allowed.value && view.is !== 'off'">
      <UiButton v-if="view.is === 'available' && view.inApp" kind="primary" icon="down2" @click="desktop.download">{{ t('updates.download') }}</UiButton>
      <UiButton v-else-if="view.is === 'ready'" kind="primary" icon="refresh" @click="install">{{ t('updates.install') }}</UiButton>
      <UiButton v-else-if="view.is !== 'loading' && view.is !== 'installing'" :loading="view.is === 'checking'" @click="checkNow">{{ t('updates.check') }}</UiButton>
    </template>
  </div>
  <Meter v-if="view.is === 'loading'" :value="view.percent" :label="t('updates.loading')" color="var(--tp-secondary)" />
  <p v-if="view.is === 'ready'" class="tp-sub">{{ t('updates.readyHint') }}</p>
  <p v-if="problem" class="tp-sub tp-warn">{{ problem }}</p>
  <UpdateDetails v-if="updates.status.value?.update_available" :status="updates.status.value" :in-app="view.is !== 'available' || view.inApp" />
</template>

<style scoped>
.panel {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 6px 0 18px;
}

.words {
  display: grid;
  flex: 1;
  gap: 2px;
}

h2 {
  font-size: 19px;
  font-weight: 640;
}
</style>
