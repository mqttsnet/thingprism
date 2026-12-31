<script setup lang="ts">
import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { useMoveConversation } from '@/features/terminal/useMoveConversation'
import { t } from '@/shared/i18n/text'
import { shortPath } from '@/shared/lib/path'
import { stampText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import UiButton from '@/shared/ui/UiButton.vue'

import { useConversations, useInstances, type Conversation } from '../api'
import { useWindowActions } from '../useWindowActions'

/** 历史: conversations of all windows, each can be gone on with. */
defineProps<{ now: Date; editable: boolean }>()
const conversations = useConversations()
const windows = useInstances()
const accounts = useAccounts()
const { providerById, providerIcon } = useVendors()
const actions = useWindowActions()
const elsewhere = useMoveConversation()
const devices = useDevices()
/** Only from one's own computer, and only where the tool can. */
const canMove = (c: Conversation) =>
  devices.byId.value.get(c.device_id)?.mine && providerById.value.get(c.provider)?.supports.includes('move_conversation')

const windowName = (id: string | null, project: string) => windows.data.value?.find((w) => w.id === id)?.name ?? shortPath(project)
const accountName = (id: string | null) => (id ? (accounts.byId.value.get(id)?.name ?? t('windows.accountGone')) : '')
</script>

<template>
  <AsyncState :query="conversations" :what="t('windows.history')">
    <EmptyState v-if="!conversations.data.value?.length" icon="chat" :title="t('windows.noHistory')" />
    <div v-else class="tp-scroll tp-table-box">
      <table class="tp-table">
        <thead>
          <tr>
            <th>{{ t('windows.column.conversation') }}</th>
            <th>{{ t('windows.column.window') }}</th>
            <th class="col-mid">{{ t('windows.column.account') }}</th>
            <th class="col-low">{{ t('windows.column.time') }}</th>
            <th><span class="tp-visually-hidden">{{ t('windows.goOn') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in conversations.data.value" :key="c.id">
            <td><b class="tp-strong">{{ c.title || t('windows.untitled') }}</b></td>
            <td class="tp-sub">{{ windowName(c.instance_id, c.project) }}</td>
            <td class="col-mid">
              <span class="who"><Icon :name="providerIcon(c.provider) ?? 'run'" :size="16" />{{ accountName(c.account_id) }}</span>
            </td>
            <td class="col-low tp-sub cell-nowrap">{{ stampText(c.updated_at, now) }}</td>
            <td class="end">
              <span v-if="editable" class="ways">
                <RowOf :name="c.title || t('windows.untitled')">
                  <IconButton v-if="canMove(c)" icon="swap" :label="t('terminal.move.action')" @click="elsewhere.open(c)" />
                  <UiButton size="s" icon="play" @click="actions.resume(c)">{{ t('windows.goOn') }}</UiButton>
                </RowOf>
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </AsyncState>
</template>

<style scoped>
.who {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.end {
  text-align: right;
}

.ways {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
</style>
