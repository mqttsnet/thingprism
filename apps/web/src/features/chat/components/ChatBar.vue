<script setup lang="ts">
import { computed } from 'vue'

import { useAccountColors } from '@/features/accounts/colors'
import ProxyName from '@/features/accounts/components/ProxyName.vue'
import { leadWindow, windowValue } from '@/features/accounts/quota'
import { useAccountUses } from '@/features/accounts/useAccountUses'
import type { Provider } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'

import { embedded } from '../embedded'
import type { ChatRow } from '../list'

/** Above the page: whose it is, on which site, live quota & thread title, and the way it goes out. */
const props = defineProps<{ row: ChatRow; provider: Provider | undefined; viewId?: string }>()
const { usesOf } = useAccountUses()
const colour = useAccountColors()
const workspaceId = useWorkspaceId()

/** The same account's coding tool, where it is signed in for work as well. */
const work = computed(() => usesOf(props.row.account).find((use) => use.use === 'work' && use.ready))
const quota = computed(() => {
  const source = props.row.login.quota?.windows?.length ? props.row.login.quota : props.row.account.quota
  const lead = leadWindow({ quota: source })
  return lead ? windowValue(lead) : ''
})
const pageTitle = computed(() => {
  if (!props.viewId) return ''
  const raw = embedded.title(props.viewId)
  if (!raw || raw.toLowerCase() === (props.provider?.name ?? '').toLowerCase()) return ''
  return raw
})
</script>

<template>
  <header class="bar">
    <i class="hue" :style="{ background: colour(row.account.color) }" aria-hidden="true" />
    <b class="tp-ellipsis">{{ row.account.name }}</b>
    <span class="tp-sub">{{ provider?.name }}</span>
    <RouterLink
      v-if="quota"
      class="tp-tag quota"
      :to="{ name: 'accounts', params: { workspaceId }, query: { id: row.account.id } }"
      :title="t('chat.details')"
    >
      {{ quota }}
    </RouterLink>
    <ProxyName class="tp-sub" :proxy-id="row.account.proxy_id" />
    <span v-if="pageTitle" class="page-title tp-sub tp-ellipsis" :title="pageTitle">{{ pageTitle }}</span>
    <span class="space" />
    <slot />
    <IconButton v-if="work" :icon="work.icon" :label="work.label" @click="work.run()" />
    <RouterLink v-slot="{ navigate }" custom :to="{ name: 'accounts', params: { workspaceId }, query: { id: row.account.id } }">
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
  border-bottom: 1px solid var(--tp-border);
}

.hue {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}

b {
  max-width: 240px;
  font-weight: 600;
}

.quota {
  flex: none;
  color: inherit;
  font-variant-numeric: tabular-nums;
  text-decoration: none;
  transition: background-color 0.14s;
}

.quota:hover {
  background: var(--tp-soft-strong);
}

.page-title {
  max-width: 280px;
  padding-left: 6px;
  border-left: 1px solid var(--tp-border);
  font-size: 12px;
}

.space {
  flex: 1;
}
</style>
