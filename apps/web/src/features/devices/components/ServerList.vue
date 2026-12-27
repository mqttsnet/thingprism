<script setup lang="ts">
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { choose, confirm } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { hostOf } from '../links'
import { SERVER_TONES, useConnectedServers, type ConnectedServer } from '../servers'
import JoinSheet from './JoinSheet.vue'

/** 连接的服务器: for whom this computer works besides itself. Only where the app runs on a computer. */
/** A link the system opened the app with; gone once the dialog is closed. */
const given = defineModel<string | null>('given', { required: true })
const servers = useConnectedServers()
const asked = ref(false)
const joining = computed({
  get: () => asked.value || !!given.value,
  set: (is) => {
    asked.value = is
    if (!is) given.value = null
  },
})

const factsOf = (server: ConnectedServer) =>
  [
    server.workspace,
    reasonText(server.reason) || t(`devices.server.state.${server.state}`),
    server.accounts ? t('accounts.accountsCount', { count: server.accounts }) : '',
  ]
    .filter(Boolean)
    .join(' · ')

async function leave(server: ConnectedServer) {
  const address = hostOf(server.address)
  const title = t('devices.server.leaveTitle', { address })
  const way = server.accounts ? await howToLeave(server, title) : (await confirm({ title, action: t('devices.disconnect') })) ? 'keep' : null
  if (way === null) return
  const left = await attempt(servers.leave(server.id, way === 'forget'), t('common.failed'))
  if (left) toastDone(t(left.value.server_told ? 'devices.server.left' : 'devices.server.leftUntold', { address }))
}

/** Sign-ins made for that server are on this computer: they stay for the next time, or go. */
function howToLeave(server: ConnectedServer, title: string) {
  return choose({
    title,
    description: t('devices.server.leaveText'),
    options: [
      { value: 'keep', icon: 'folder', label: t('devices.server.keep'), hint: t('devices.server.keepHint', { folder: server.folder }) },
      { value: 'forget', icon: 'trash', label: t('devices.server.forget'), hint: t('devices.server.forgetHint') },
    ],
  })
}
</script>

<template>
  <DrawerSection v-if="servers.isSuccess.value" :title="t('devices.server.title')" class="servers">
    <template #action><UiButton kind="link" icon="plus" @click="joining = true">{{ t('devices.join.title') }}</UiButton></template>
    <p v-if="!servers.data.value?.length" class="tp-sub">{{ t('devices.server.none') }}</p>
    <SettingRow v-for="server in servers.data.value" :key="server.id" icon="server" :title="hostOf(server.address)" data-testid="server-row">
      <template #description><StatusDot :tone="SERVER_TONES[server.state]" /> {{ factsOf(server) }}</template>
      <UiButton size="s" @click="leave(server)">{{ t('devices.disconnect') }}</UiButton>
    </SettingRow>
    <JoinSheet v-model:open="joining" :given="given" />
  </DrawerSection>
</template>

<style scoped>
.servers {
  margin-top: 28px;
}
</style>
