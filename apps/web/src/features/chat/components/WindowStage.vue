<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import OtpBox from '@/features/accounts/components/OtpBox.vue'
import type { Account } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Halo from '@/shared/ui/Halo.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { WebView } from '../api'
import { embedded } from '../embedded'

/**
 * A page that is in a browser window of its own: what it is doing, and the way to it. That browser does
 * not tell who is signed in unless it is controlled, and a controlled one says so to every site. So
 * after a sign-in the user presses 「登录好了」 once.
 */
const props = defineProps<{
  account: Pick<Account, 'has_otp'> & Partial<Account>
  provider: Provider | undefined
  icon?: string
  view: WebView | undefined
  /** Nobody is signed in there, as far as is known. */
  needsLogin: boolean
  busy: boolean
}>()
const emit = defineEmits<{ open: []; inApp: []; close: []; confirm: [] }>()

/** The app may show it right here. Which way it takes is known when it opens, so nothing is promised before. */
const maybeHere = ref(false)
onMounted(async () => (maybeHere.value = (await embedded.support()).native))

const site = computed(() => props.provider?.name ?? props.view?.title ?? '')
const state = computed(() => props.view?.state ?? 'closed')
const isOpen = computed(() => state.value === 'open' || state.value === 'cut')
const asks = computed(() => props.needsLogin && state.value === 'open' && props.view?.applies.signed_in === false)

const text = computed<{ title: string; description?: string; look?: 'running' | 'bad' }>(() => {
  if (state.value === 'opening') return { title: t('chat.opening'), look: 'running' }
  if (state.value === 'cut') return { title: t('chat.cut'), description: reasonText(props.view?.reason), look: 'bad' }
  if (asks.value) return { title: t('chat.signIn', { site: site.value }), description: t('chat.confirmWhy') }
  if (isOpen.value) return { title: t('chat.inWindow'), description: t('chat.inWindowHint') }
  const why = reasonText(props.view?.reason)
  if (why) return { title: t('chat.closedBecause'), description: why, look: 'bad' }
  if (props.needsLogin) return { title: t('chat.signIn', { site: site.value }), description: t('chat.signInHint') }
  return { title: t('chat.openTitle', { site: site.value }), description: t(maybeHere.value ? 'chat.openHintInApp' : 'chat.openHint') }
})
</script>

<template>
  <div class="stage">
    <Halo :icon="text.look === 'bad' ? 'warn' : (icon ?? 'chat')" :state="text.look" :title="text.title" :description="text.description">
      <OtpBox v-if="needsLogin && account.has_otp" :account="account as Account" class="otp" />
      <div class="actions">
        <template v-if="asks">
          <UiButton kind="primary" icon="check" :loading="busy" @click="emit('confirm')">{{ t('chat.confirm') }}</UiButton>
          <UiButton icon="open" :disabled="busy" @click="emit('open')">{{ t('chat.toWindow') }}</UiButton>
        </template>
        <template v-else-if="isOpen">
          <UiButton kind="primary" icon="open" :loading="busy" @click="emit('open')">{{ t('chat.toWindow') }}</UiButton>
          <UiButton v-if="maybeHere && view?.engine === 'browser'" icon="dockdown" :disabled="busy" @click="emit('inApp')">{{ t('chat.openInTab') }}</UiButton>
          <UiButton icon="x" :disabled="busy" @click="emit('close')">{{ t('chat.closeWindow') }}</UiButton>
        </template>
        <template v-else-if="state === 'closed'">
          <UiButton kind="primary" icon="open" :loading="busy" @click="emit('open')">
            {{ t(needsLogin ? 'chat.signInOnSite' : 'chat.open') }}
          </UiButton>
          <UiButton v-if="maybeHere && view?.engine === 'browser'" icon="dockdown" :disabled="busy" @click="emit('inApp')">{{ t('chat.openInTab') }}</UiButton>
        </template>
      </div>
      <p v-if="!maybeHere && state !== 'opening'" class="tp-sub">{{ t('chat.desktopTip') }}</p>
      <p v-if="view?.note" class="tp-sub">{{ reasonText(view.note) }}</p>
      <slot />
    </Halo>
  </div>
</template>

<style scoped>
.stage {
  display: grid;
  flex: 1;
  place-items: center;
  overflow: auto;
  padding: 24px;
}

.stage > * {
  max-width: 440px;
}

.otp {
  width: 300px;
  max-width: 100%;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  min-height: 38px;
  margin-top: 6px;
}
</style>
