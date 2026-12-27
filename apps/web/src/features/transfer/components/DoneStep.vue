<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts, type Account } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors, type Use } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { listText, t } from '@/shared/i18n/text'
import Halo from '@/shared/ui/Halo.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Imported } from '../api'

/** What came of it, and what is left to do: signing in, account by account. */
const props = defineProps<{ result: Imported }>()
const emit = defineEmits<{ leave: [] }>()
const accounts = useAccounts()
const flow = useSignInFlow()
const { vendorIcon, providerName } = useVendors()

const count = computed(() => props.result.added.length + props.result.updated.length)
const summary = computed(() => {
  const [added, updated] = [props.result.added.length, props.result.updated.length]
  if (added && updated) return t('transfer.done.all', { added, updated })
  if (added) return t('transfer.done.added', { count: added })
  return updated ? t('transfer.done.updated', { count: updated }) : undefined
})

interface ToSignIn {
  id: string
  account: Account
  provider: string
  use: Use
}
const waiting = computed<ToSignIn[]>(() =>
  props.result.to_sign_in.flatMap((id) => {
    const account = accounts.byId.value.get(id)
    const login = account?.logins.find((l) => l.account_id === id)
    return account && login?.status === 'needs_login' ? [{ id, account, provider: login.provider, use: login.use }] : []
  }),
)

function signIn({ account, use }: ToSignIn) {
  emit('leave')
  flow.open({ kind: 'login', account, use })
}
</script>

<template>
  <Halo
    :icon="count ? 'check' : 'warn'"
    :state="count ? 'good' : 'bad'"
    :title="t(count ? 'transfer.done.title' : 'transfer.done.nothingTitle')"
    :description="summary"
  />
  <section v-if="waiting.length">
    <h3>{{ t('transfer.done.toSignIn') }}</h3>
    <ul>
      <li v-for="login in waiting" :key="login.id">
        <Tile :icon="vendorIcon(login.account.vendor_id)" size="s" />
        <b class="tp-ellipsis">{{ login.account.name }}</b>
        <span class="tp-sub">{{ providerName(login.provider) }}</span>
        <UiButton size="s" @click="signIn(login)">{{ t('transfer.done.signIn') }}</UiButton>
      </li>
    </ul>
  </section>
  <section v-if="result.skipped.length">
    <h3>{{ t('transfer.done.skipped') }}</h3>
    <ul>
      <li v-for="account in result.skipped" :key="account.key">
        <b class="tp-ellipsis">{{ account.name }}</b>
        <span class="tp-sub">{{ reasonText(account.reason) }}</span>
      </li>
    </ul>
  </section>
  <p v-if="result.not_in_pool.length" class="tp-sub tp-warn pool">
    {{ t('transfer.done.pool', { names: listText(result.not_in_pool) }) }}
  </p>
</template>

<style scoped>
section,
.pool {
  margin-top: 18px;
}

h3 {
  font-size: 13px;
  font-weight: 600;
}

li {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 44px;
}

b {
  flex: 1;
  font-weight: 500;
}
</style>
