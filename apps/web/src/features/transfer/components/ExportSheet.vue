<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import OwnPassword from '@/features/account/components/OwnPassword.vue'
import { useAccounts, type Account } from '@/features/accounts/api'
import { localeOf, timezoneOf } from '@/features/accounts/region'
import { useVendors } from '@/features/accounts/vendors'
import { useProxies } from '@/features/proxies/api'
import { reportError } from '@/shared/api/attempt'
import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { saveFile } from '@/shared/lib/download'
import { languageText, zoneText } from '@/shared/lib/region'
import RadioList from '@/shared/ui/RadioList.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTransferApi } from '../api'
import { exportName } from '../saveMove'
import { PASSWORD_LEAST, serverIsHere, USE_DAYS } from '../state'
import { useTransferFlow } from '../transferFlow'

/** 导出: the chosen accounts into one file, locked with a password. */
const flow = useTransferFlow()
const api = useTransferApi()
const accounts = useAccounts()
const proxies = useProxies()
const { vendorIcon, providerById } = useVendors()
/** The sign-ins pass through a server that somebody else may run. */
const away = !serverIsHere(window.location.hostname)

const open = computed({ get: () => flow.exporting !== null, set: (is) => is || flow.closeExport() })
/** Two logins of one account are one account. */
const list = computed<Account[]>(() => [
  ...new Set((flow.exporting ?? []).flatMap((id) => accounts.byId.value.get(id) ?? [])),
])

/** Only what works here now can be moved, and only by tools that take it on another computer. */
const canMove = computed(() =>
  list.value.some((a) => a.logins.some((l) => l.status === 'ok' && providerById.value.get(l.provider)?.supports.includes('move'))),
)
const signIns = ref<'stay' | 'move'>('stay')
const ways = computed(() =>
  (['stay', 'move'] as const).map((value) => ({ value, label: t(`transfer.export.${value}`), hint: t(`transfer.export.${value}Hint`) })),
)
const password = ref('')
const myPassword = ref('')
const myError = ref<string | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
watch(open, () => {
  signIns.value = 'stay'
  password.value = myPassword.value = ''
  error.value = myError.value = null
})
watch(password, () => (error.value = null))
watch(myPassword, () => (myError.value = null))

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
  const body = { ids: list.value.map((a) => a.id), password: password.value, my_password: myPassword.value }
  busy.value = true
  try {
    if (signIns.value === 'move') {
      // The computers set the sign-ins aside; the other dialog goes on from there.
      const started = await api.startMove(body)
      flow.exported()
      flow.openMove(started.id)
    } else {
      saveFile(exportName(), await api.exportFile(body))
      toastDone(t('transfer.export.done', { count }))
      flow.exported()
    }
  } catch (failure) {
    if (failure instanceof ApiError && failure.code === 'wrong_password') myError.value = errorText(failure, t('common.failed'))
    else reportError(failure, t('common.failed'))
  }
  busy.value = false
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('transfer.export.title', { count: list.length })" :description="t('transfer.export.description')" :width="560">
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
      <RadioList v-if="canMove" v-model="signIns" class="password" :label="t('transfer.export.signIns')" :options="ways" />
      <TextField
        v-model="password"
        type="password"
        reveal
        maxlength="256"
        :label="t('transfer.export.passwordLabel')"
        :hint="t('transfer.export.passwordHint', { least: PASSWORD_LEAST })"
        :error="error"
        autocomplete="new-password"
        autofocus
      />
      <p class="tp-sub note">{{ t('transfer.export.warning') }}</p>
      <OwnPassword
        v-model="myPassword"
        class="password"
        :label="t('transfer.export.myPassword')"
        :hint="t('transfer.export.myPasswordHint')"
        :error="myError"
      />
      <div v-if="signIns === 'move'" class="then">
        <b>{{ t('transfer.export.moveTitle') }}</b>
        <span class="tp-sub">{{ t('transfer.export.moveSteps', { days: USE_DAYS }) }}</span>
        <span v-if="away" class="tp-warn">{{ t('transfer.export.moveTrust') }}</span>
      </div>
      <p v-else-if="!canMove" class="tp-sub note">{{ t('transfer.export.onlyStay') }}</p>
    </form>
    <template #footer>
      <UiButton
        kind="primary"
        type="submit"
        form="transfer-export"
        wide
        :loading="busy"
        :disabled="!list.length || !myPassword"
      >
        {{ t(signIns === 'move' ? 'transfer.export.runMove' : 'transfer.export.run') }}
      </UiButton>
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

.then {
  display: grid;
  gap: 3px;
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}
</style>
