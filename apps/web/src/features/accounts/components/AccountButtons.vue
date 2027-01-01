<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { parsePinned, togglePinned } from '@/shared/lib/pinned'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account } from '../api'
import { useCustomToolFlow } from '@/features/customTools/flow'
import { useWindowActions } from '@/features/instances/useWindowActions'
import { useTransferFlow } from '@/features/transfer/transferFlow'

import { useKeyTest } from '../keyTest'
import { useAccountActions } from '../useAccountActions'
import { useAccountRights } from '../useAccountRights'
import { useAccountUses } from '../useAccountUses'
import { useOtp } from '../useOtp'
import { isAdded } from '../vendors'

/** The buttons at the end of a row: one per login, and everything else in a menu. */
const props = defineProps<{ account: Account; /** With words on the first one: there is room on a card. */ named?: boolean }>()

const { allowed } = useWorkspace()
const preferences = usePreferences()
const rights = useAccountRights()
const { usesOf, moreUsesOf } = useAccountUses()
const actions = useAccountActions()
const otp = useOtp()
const windows = useWindowActions()
const custom = useCustomToolFlow()
const transfer = useTransferFlow()
const keyTest = useKeyTest()

const uses = computed(() => usesOf(props.account))

const menu = computed<MenuAction[]>(() => {
  const { account } = props
  // Pools and the default are about work and the gateway; an account only used for chat has neither.
  const works = account.logins.some((l) => l.use !== 'chat')
  const work = uses.value.find((u) => u.use === 'work' && u.ready)?.provider
  const login = work && account.logins.find((l) => l.provider === work.id)
  const isPinned = parsePinned(preferences.pinnedAccounts).has(account.id)
  return [
    ...moreUsesOf(account).map((use) => ({ key: `also-${use.use}`, icon: use.icon, label: use.label, run: use.run })),
    {
      key: 'pin',
      icon: 'pin',
      label: t(isPinned ? 'accounts.action.unpin' : 'accounts.action.pin'),
      run: () => {
        preferences.pinnedAccounts = togglePinned(preferences.pinnedAccounts, account.id)
      },
    },
    ...(work && login ? [{ key: 'temporary', icon: 'clock', label: t('windows.temporary.open'), run: () => void windows.openTemporary(work, login.account_id) }] : []),
    ...(rights.manages.value && works && account.kind === 'tool' && !account.is_default
      ? [{ key: 'default', icon: 'star', label: t('accounts.action.makeDefault'), run: () => void actions.makeDefault(account) }]
      : []),
    ...(account.kind === 'api' && allowed('gateway.manage')
      ? [{ key: 'test', icon: 'radar', label: t('accounts.test.start'), run: () => keyTest.open({ kind: 'account', accountId: account.id, name: account.name }) }]
      : []),
    ...(actions.canApplyToCli(account)
      ? [{ key: 'apply-cli', icon: 'swap', label: t('accounts.action.applyCli'), run: () => void actions.applyToCli(account) }]
      : []),
    ...(rights.mayPool.value && works ? [{ key: 'pool', icon: 'pool', label: t('accounts.action.pool'), run: () => void actions.setPool([account]) }] : []),
    { key: 'proxy', icon: 'globe', label: t('accounts.action.proxy'), run: () => void actions.setProxy([account]) },
    { key: 'tags', icon: 'tag', label: t('accounts.action.tags'), run: () => void actions.setTags(account) },
    ...(account.has_otp ? [{ key: 'otp', icon: 'clock', label: t('accounts.action.copyCode'), run: () => void otp.copy(account) }] : []),
    {
      key: 'pause',
      icon: account.status === 'paused' ? 'play' : 'pause',
      label: t(account.status === 'paused' ? 'accounts.action.resume' : 'accounts.action.pause'),
      run: () => void actions.togglePaused(account),
    },
    ...(isAdded(account.provider) && account.device_id ? [{ key: 'tool', icon: 'sliders', label: t('customTool.settings'), run: () => custom.open({ kind: 'edit', deviceId: account.device_id!, provider: account.provider }) }] : []),
    ...(allowed('accounts.export') ? [{ key: 'export', icon: 'up2', label: t('accounts.action.export'), run: () => transfer.openExport([account.id]) }] : []),
    { key: 'remove', icon: 'trash', label: t('accounts.action.remove'), run: () => actions.remove([account]) },
  ]
})
</script>

<template>
  <div class="buttons" @click.stop>
    <RowOf :name="account.name">
      <template v-if="rights.mayChange(account)">
        <template v-for="(use, n) in uses" :key="use.use">
          <UiButton v-if="named && n === 0" size="s" :kind="use.ready ? 'soft' : 'primary'" :icon="use.icon" :title="use.label" @click="use.run">{{ t(use.ready ? `accounts.card.use.${use.use}` : 'accounts.signInAgain') }}</UiButton>
          <IconButton v-else :icon="use.icon" :label="use.label" accent @click="use.run" />
        </template>
        <ActionMenu :actions="menu" :label="t('accounts.moreFor', { name: account.name })" />
      </template>
    </RowOf>
  </div>
</template>

<style scoped>
.buttons {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
}
</style>
