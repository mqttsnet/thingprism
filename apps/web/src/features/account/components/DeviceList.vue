<script setup lang="ts">
import { attempt } from '@/shared/api/attempt'
import { hasText, t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { describeUserAgent } from '@/shared/lib/userAgent'
import AsyncState from '@/shared/ui/AsyncState.vue'
import { confirm } from '@/shared/ui/dialogs'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSecurityApi, useSignedIn, type SignedInDevice } from '../api'

/** Where this user is signed in, with the way to end each. */
const devices = useSignedIn()
const api = useSecurityApi()
const now = useNow()

const nameOf = (device: SignedInDevice) => describeUserAgent(device.user_agent)
const factsOf = (device: SignedInDevice) => {
  const how = `securityEvent.method.${device.method}`
  return [
    hasText(how) ? t(how) : device.method,
    device.mfa && t('account.devices.twoStep'),
    device.ip,
    device.last_seen_at ? t('account.devices.seen', { when: sinceText(device.last_seen_at, now.value) }) : t('account.devices.since', { when: sinceText(device.created_at, now.value) }),
  ]
    .filter(Boolean)
    .join(' · ')
}

async function signOut(device: SignedInDevice) {
  const sure = await confirm({ title: t('account.devices.endTitle', { name: nameOf(device) }), description: t('account.devices.endText'), action: t('me.signOut') })
  if (sure && (await attempt(api.signOut(device.id), t('common.failed')))) toastDone(t('account.devices.ended', { name: nameOf(device) }))
}
</script>

<template>
  <AsyncState :query="devices" :what="t('me.sessions')">
    <SettingRow v-for="device in devices.data.value" :key="device.id" icon="pc" :title="nameOf(device)" :description="factsOf(device)" data-testid="device-row">
      <span v-if="device.current" class="tp-sub">{{ t('account.devices.this') }}</span>
      <UiButton v-else size="s" @click="signOut(device)">{{ t('me.signOut') }}</UiButton>
    </SettingRow>
  </AsyncState>
</template>
