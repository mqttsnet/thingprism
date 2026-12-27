<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'

import mark from '@/assets/brand/mark.svg'
import { useEmailText } from '@/app/emailText'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useExistingSignIns } from '@/features/accounts/useExistingSignIns'
import { useVendors } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

/**
 * The first thing somebody sees on their own computer: what is signed in here already, and one button that
 * adds it. The computer needs a moment after its first start until it can say what it has.
 */
const LOOK_EVERY = 1_500
const LOOK_FOR = 15_000

const router = useRouter()
const workspaceId = useWorkspaceId()
const signIn = useSignInFlow()
const emailText = useEmailText()
const { providerName, providerIcon } = useVendors()

const looking = ref(true)
const enough = setTimeout(() => (looking.value = false), LOOK_FOR)
onBeforeUnmount(() => clearTimeout(enough))
const { fresh, busy, add } = useExistingSignIns(() => (looking.value ? LOOK_EVERY : false))
const state = computed(() => (fresh.value.length ? 'found' : looking.value ? 'looking' : 'none'))

const leave = () => router.replace({ name: 'overview', params: { workspaceId: workspaceId.value } })

async function take() {
  const count = await add(fresh.value)
  if (!count) return
  await leave()
  toastDone(t('welcome.added', { count }))
}

async function addAnother() {
  await leave()
  signIn.open({ kind: 'add' })
}
</script>

<template>
  <div class="welcome" data-testid="welcome">
    <div class="inside">
      <img :src="mark" alt="" />
      <h1>{{ t('welcome.title') }}</h1>
      <p class="tp-sub">{{ t('welcome.local') }}</p>
      <div class="found" aria-live="polite">
        <template v-if="state === 'found'">
          <div v-for="item in fresh" :key="`${item.device_id}/${item.provider}`" class="line">
            <Tile :icon="providerIcon(item.provider)" />
            <span class="words">
              <b>{{ t('welcome.signedIn', { tool: providerName(item.provider) }) }}</b>
              <span v-if="item.email || item.plan" class="tp-sub">{{ [emailText(item.email), item.plan].filter(Boolean).join(' · ') }}</span>
            </span>
            <Icon name="check" class="ok" />
          </div>
        </template>
        <p v-else-if="state === 'looking'" class="tp-sub still"><Icon name="refresh" :size="16" class="spin" />{{ t('welcome.looking') }}</p>
        <p v-else class="tp-sub still">{{ t('welcome.none') }}</p>
      </div>
      <template v-if="state === 'found'">
        <UiButton kind="primary" wide :loading="busy" @click="take">{{ t('welcome.take', { count: fresh.length }) }}</UiButton>
        <p class="tp-sub note">{{ t('welcome.untouched') }}</p>
      </template>
      <UiButton v-else-if="state === 'none'" kind="primary" wide icon="plus" @click="addAnother">{{ t('welcome.add') }}</UiButton>
      <UiButton kind="link" class="later" :disabled="busy" @click="leave">{{ t('welcome.later') }}</UiButton>
    </div>
  </div>
</template>

<style scoped>
/* Over the whole window: the rail beside it would offer ten places before the first step. */
.welcome {
  position: fixed;
  z-index: 35;
  inset: 0;
  display: grid;
  place-items: center;
  overflow: auto;
  padding: 24px;
  background: var(--tp-surface);
}

.inside {
  width: min(430px, 100%);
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

.found {
  display: grid;
  gap: 8px;
  min-height: 60px;
  margin: 26px 0 20px;
}

.line {
  --tp-inset: var(--tp-surface);

  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 60px;
  padding: 0 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
  text-align: left;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

.words b {
  font-weight: 550;
}

.ok {
  color: var(--tp-success);
}

.still {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.spin {
  animation: tp-spin 1s linear infinite;
}

.note {
  margin-top: 10px;
}

.later {
  margin-top: 14px;
}
</style>
