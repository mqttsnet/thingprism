<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts, type Account } from '@/features/accounts/api'
import { localeOf, timezoneOf } from '@/features/accounts/region'
import { useVendors } from '@/features/accounts/vendors'
import { useProxies } from '@/features/proxies/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { saveFile } from '@/shared/lib/download'
import { languageText, zoneText } from '@/shared/lib/region'
import Sheet from '@/shared/ui/Sheet.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTransferApi } from '../api'
import { PASSWORD_LEAST } from '../state'
import { useTransferFlow } from '../transferFlow'
import PasswordField from './PasswordField.vue'

/** 导出: the chosen accounts into one file, locked with a password. */
const flow = useTransferFlow()
const api = useTransferApi()
const accounts = useAccounts()
const proxies = useProxies()
const { vendorIcon } = useVendors()

const open = computed({ get: () => flow.exporting !== null, set: (is) => is || flow.closeExport() })
/** Two logins of one account are one account. */
const list = computed<Account[]>(() => [
  ...new Set((flow.exporting ?? []).flatMap((id) => accounts.byId.value.get(id) ?? [])),
])

const password = ref('')
const error = ref<string | null>(null)
const busy = ref(false)
watch(open, () => {
  password.value = ''
  error.value = null
})
watch(password, () => (error.value = null))

function lineOf(account: Account): string {
  const proxy = account.proxy_id ? proxies.byId.value.get(account.proxy_id) : undefined
  const zone = zoneText(timezoneOf(account, proxy?.exit).value, new Date())
  return [proxy?.name ?? t('accounts.direct'), zone, languageText(localeOf(account, proxy?.exit).value)].join(' · ')
}

async function run() {
  if (password.value.length < PASSWORD_LEAST) {
    error.value = t('transfer.export.passwordHint', { least: PASSWORD_LEAST })
    return
  }
  const count = list.value.length
  busy.value = true
  const file = await attempt(api.exportFile({ ids: list.value.map((a) => a.id), password: password.value }), t('common.failed'))
  busy.value = false
  if (!file) return
  const date = new Date().toISOString().slice(0, 10)
  saveFile(`${t('transfer.export.fileName', { date })}.tpx`, file.value)
  toastDone(t('transfer.export.done', { count }))
  flow.exported()
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('transfer.export.title', { count: list.length })" :description="t('transfer.export.description')" :width="480">
    <form id="transfer-export" @submit.prevent="run">
      <ul class="list">
        <li v-for="account in list" :key="account.id">
          <Tile :icon="vendorIcon(account.vendor_id)" size="s" />
          <span class="words">
            <b class="tp-ellipsis">{{ account.name }}</b>
            <span class="tp-sub tp-ellipsis">{{ lineOf(account) }}</span>
          </span>
        </li>
      </ul>
      <PasswordField
        v-model="password"
        class="password"
        :label="t('transfer.export.passwordLabel')"
        :hint="t('transfer.export.passwordHint', { least: PASSWORD_LEAST })"
        :error="error"
        autocomplete="new-password"
        autofocus
      />
      <p class="tp-sub note">{{ t('transfer.export.warning') }}</p>
      <p class="tp-sub note">{{ t('transfer.export.signIns') }}</p>
    </form>
    <template #footer>
      <UiButton kind="primary" type="submit" form="transfer-export" wide :loading="busy" :disabled="!list.length">{{ t('transfer.export.run') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.list {
  overflow-y: auto;
  max-height: 232px;
  margin: 14px 0 0;
}

.list li {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 46px;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

.password {
  margin-top: 14px;
}

.note {
  margin-top: 10px;
}
</style>
