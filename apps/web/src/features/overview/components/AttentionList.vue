<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import type { Account } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { expiresSoon } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import type { Proxy } from '@/features/proxies/api'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { daysLeft, expiryText } from '@/shared/lib/time'
import Banner from '@/shared/ui/Banner.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/** What waits for the user, each with the button that solves it. Not shown when nothing does. */
const props = defineProps<{ accounts: readonly Account[]; proxies: readonly Proxy[]; now: Date }>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const signIn = useSignInFlow()
const { vendorLabel, providerById } = useVendors()

interface Task {
  key: string
  icon: string
  text: string
  name: string
  when?: string
  detail: string
  action: string
  run: () => void
}

const go = (name: string, id: string) => void router.push({ name, params: { workspaceId: workspaceId.value }, query: { id } })
const active = computed(() => props.accounts.filter((a) => a.status !== 'paused'))

const tasks = computed<Task[]>(() => [
  ...active.value
    .filter((a) => a.status === 'needs_login')
    .map((account) => ({
      key: `login:${account.id}`,
      icon: 'key',
      text: 'overview.loginExpired',
      name: account.name,
      detail: vendorLabel(account.vendor_id),
      action: t('overview.signIn'),
      run: () => signIn.open({ kind: 'login', account, use: providerById.value.get(account.provider)?.use ?? 'work' }),
    })),
  ...props.proxies
    .filter((p) => p.state === 'down' || p.state === 'changed')
    .map((proxy) => ({
      key: `proxy:${proxy.id}`,
      icon: 'globe',
      text: proxy.state === 'down' ? 'overview.proxyDown' : 'overview.exitChanged',
      name: proxy.name,
      detail: t('overview.proxyAccounts', { count: proxy.accounts }),
      action: t('overview.solve'),
      run: () => go('proxies', proxy.id),
    })),
  ...active.value
    .filter((a) => expiresSoon(a, props.now))
    .map((account) => ({
      key: `expiry:${account.id}`,
      icon: 'clock',
      text: 'overview.expiring',
      name: account.name,
      when: expiryText(daysLeft(account.expires_on, props.now)!),
      detail: [vendorLabel(account.vendor_id), account.plan].filter(Boolean).join(' · '),
      action: t('overview.look'),
      run: () => go('accounts', account.id),
    })),
])
</script>

<template>
  <section v-if="tasks.length" class="attention">
    <h2 class="tp-heading">{{ t('overview.attention') }}</h2>
    <Banner v-for="task in tasks" :key="task.key" :icon="task.icon">
      <i18n-t :keypath="task.text" scope="global">
        <template #name><b>{{ task.name }}</b></template>
        <template #when>{{ task.when }}</template>
      </i18n-t>
      <span class="tp-sub detail">{{ task.detail }}</span>
      <template #action><UiButton @click="task.run()">{{ task.action }}</UiButton></template>
    </Banner>
  </section>
</template>

<style scoped>
.attention {
  display: grid;
  gap: 8px;
  margin-top: auto;
}

.detail {
  margin-left: 6px;
}
</style>
