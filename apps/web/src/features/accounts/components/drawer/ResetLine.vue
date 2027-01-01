<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { vendor } from '@/providers/registry'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { confirm } from '@/shared/ui/dialogs'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi, useAccounts, type Account } from '../../api'
import { resetQuestion, resetsText } from '../../quota'
import { accountHint } from '../../state'
import { useVendors } from '../../vendors'

/**
 * What the vendor has given to fill the quota up at once, and using one. It cannot be undone: it is asked about
 * first, and as long as nobody knows how the last one ended, pressing again is that one and no second one.
 */
const props = defineProps<{ account: Account; now: Date; editable?: boolean }>()
const api = useAccountApi()
const preferences = usePreferences()
const { shared } = useAccounts()
const { providerById } = useVendors()

const text = computed(() => resetsText(props.account, props.now))
const use = computed(() => props.account.reset_use ?? null)
const offered = computed(() => !!props.editable && !!providerById.value.get(props.account.provider)?.supports.includes('use_reset'))
/** Of an attempt nobody knows the end of, also when there is none left: it may have been the last. */
const can = computed(() => offered.value && (!!text.value || use.value?.state === 'unsure'))
const page = computed(() => vendor(props.account.provider).resetPage)
const pressed = ref(false)
const running = computed(() => pressed.value || use.value?.state === 'running')

async function press() {
  if (use.value?.state !== 'unsure') {
    const question = resetQuestion(props.account, accountHint(props.account, preferences.hideEmails, shared.value), props.now)
    if (!(await confirm(question))) return
  }
  pressed.value = true
  await attempt(api.useReset(props.account.id), t('common.failed'))
  pressed.value = false
}

watch(
  () => [props.account.id, use.value?.state] as const,
  ([id, state], [before, was]) => {
    if (id !== before || was !== 'running' || state === 'running' || !use.value) return
    if (state === 'done') toastDone(reasonText(use.value.message))
    else toastError(reasonText(use.value.message))
  },
)
</script>

<template>
  <div v-if="text || use" class="resets tp-sub">
    <p v-if="text">{{ text }}</p>
    <p v-if="running">{{ t('accounts.reset.running') }}</p>
    <p v-else-if="use?.message" :class="{ 'tp-warn': use.state !== 'done' }">{{ reasonText(use.message) }}</p>
    <span v-if="can || (text && page)" class="ways">
      <UiButton v-if="can" size="s" icon="turn" :loading="running" :disabled="running" @click="press">
        {{ t(use?.state === 'unsure' ? 'accounts.reset.again' : 'accounts.reset.use') }}
      </UiButton>
      <UiButton v-if="page" kind="link" size="s" icon="open" @click="openExternal(page)">{{ t('quota.useReset') }}</UiButton>
    </span>
  </div>
</template>

<style scoped>
.resets {
  display: grid;
  gap: 8px;
  margin: -6px 0 22px;
}

.ways {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
}
</style>
