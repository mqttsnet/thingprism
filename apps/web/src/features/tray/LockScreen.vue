<script setup lang="ts">
import { onScopeDispose, ref } from 'vue'

import mark from '@/assets/brand/mark.svg'
import { t } from '@/shared/i18n/text'
import { appLock, onLock } from '@/shared/native/desktop'
import { useOverlay } from '@/shared/ui/overlays'
import UiButton from '@/shared/ui/UiButton.vue'
import { useFocusTrap } from '@/shared/ui/useFocusTrap'

/**
 * Covers everything while the app is locked. The shell decides when, and asks the system before it opens. Until
 * it has answered for the first time nothing is shown either: the page may have been loaded behind the lock.
 */
const root = ref<HTMLElement | null>(null)
const locked = ref(true)
const known = ref(false)
const busy = ref(false)
const failed = ref(false)

const stop = onLock((is) => (locked.value = is))
onScopeDispose(stop)
void appLock
  .read()
  .then((state) => (locked.value = state.locked))
  .catch(() => (locked.value = false)) // an older app does not lock
  .finally(() => (known.value = true))

useOverlay(locked, () => undefined)
useFocusTrap(root, locked)

async function open() {
  busy.value = true
  failed.value = false
  try {
    if (await appLock.open(t('lock.reason'))) locked.value = false
  } catch {
    failed.value = true
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="locked" ref="root" class="lock" role="dialog" aria-modal="true" :aria-label="t('lock.title')" tabindex="-1" data-testid="lock">
      <div v-if="known" class="inside">
        <img :src="mark" alt="" />
        <h1>{{ t('lock.title') }}</h1>
        <p class="tp-sub">{{ failed ? t('lock.failed') : t('lock.hint') }}</p>
        <UiButton kind="primary" icon="lock" :loading="busy" data-autofocus @click="open">{{ t('lock.open') }}</UiButton>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
/* Above everything, messages and open sheets included. */
.lock {
  position: fixed;
  z-index: 10000;
  inset: 0;
  display: grid;
  place-items: center;
  background: var(--tp-surface);
  outline: none;
}

.inside {
  display: grid;
  justify-items: center;
  padding: 24px;
  text-align: center;
}

img {
  width: 76px;
  height: 76px;
}

h1 {
  margin: 18px 0 4px;
  font-size: 25px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

p {
  margin-bottom: 24px;
}
</style>
