<script setup lang="ts">
import { computed } from 'vue'

import ProxyName from '@/features/accounts/components/ProxyName.vue'
import { useAccountUses } from '@/features/accounts/useAccountUses'
import type { Provider } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'

import type { ChatRow } from '../list'

/** Above the page: whose it is, on which site, and the way it goes out. Never an address or a password. */
const props = defineProps<{ row: ChatRow; provider: Provider | undefined }>()
const { usesOf } = useAccountUses()
const workspaceId = useWorkspaceId()

/** The same account's coding tool, where it is signed in for work as well. */
const work = computed(() => usesOf(props.row.account).find((use) => use.use === 'work' && use.ready))
</script>

<template>
  <header class="bar">
    <b class="tp-ellipsis">{{ row.account.name }}</b>
    <span class="tp-sub">{{ provider?.name }}</span>
    <ProxyName class="tp-sub" :proxy-id="row.account.proxy_id" />
    <span class="space" />
    <slot />
    <IconButton v-if="work" :icon="work.icon" :label="work.label" @click="work.run()" />
    <RouterLink v-slot="{ navigate }" custom :to="{ name: 'accounts', params: { workspaceId }, query: { account: row.account.id } }">
      <IconButton icon="more" :label="t('chat.details')" @click="navigate()" />
    </RouterLink>
  </header>
</template>

<style scoped>
.bar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  height: 46px;
  padding: 0 12px 0 20px;
  border-bottom: 1px solid var(--tp-line);
}

b {
  max-width: 240px;
  font-weight: 600;
}

.space {
  flex: 1;
}
</style>
