<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { parsePinned, pinnedFirst } from '@/shared/lib/pinned'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import CardGrid from '@/shared/ui/card/CardGrid.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import { FEW } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { usePoolApi, usePools } from '../api'
import NewPoolSheet from '../components/NewPoolSheet.vue'
import PoolDetails from '../components/PoolDetails.vue'
import { poolSuggestions, type PoolSuggestion } from '../suggestions'
import { usePoolCard } from '../usePoolCard'

/** Accounts that stand in for each other: pick a pool at the left, see and change it at the right. */
const { allowed } = useWorkspace()
const preferences = usePreferences()
const canEdit = computed(() => allowed('pools.manage'))
const pools = usePools()
const poolApi = usePoolApi()
const accounts = useAccounts()
const { providers } = useVendors()
const now = useNow()
const chosen = useQueryParam('id')
const creating = ref(false)
const quickBusy = ref<string | null>(null)
const search = ref('')

const list = computed(() => pools.data.value ?? [])
const pinnedSet = computed(() => parsePinned(preferences.pinnedPools))
const card = usePoolCard(() => pinnedSet.value)
const suggestions = computed(() => poolSuggestions(accounts.data.value ?? [], providers.value))
const shown = computed(() => {
  const words = search.value.toLowerCase().split(/\s+/).filter(Boolean)
  const filtered = words.length
    ? list.value.filter((p) => words.every((w) => [p.name, p.provider ?? ''].join(' ').toLowerCase().includes(w)))
    : list.value
  return pinnedFirst(filtered, pinnedSet.value)
})
const current = computed(() => shown.value.find((p) => p.id === chosen.value) ?? shown.value[0] ?? list.value[0])

async function createSuggested(suggestion: PoolSuggestion) {
  quickBusy.value = suggestion.key
  const name = t('pools.defaultName', { tool: suggestion.providerName ?? 'API' })
  const answer = await attempt(
    poolApi.create({
      use: suggestion.use,
      provider: suggestion.provider,
      name,
      account_ids: suggestion.accountIds,
    }),
    t('common.failed'),
  )
  quickBusy.value = null
  if (!answer) return
  chosen.value = answer.value.id
  toastDone(t('pools.created', { name: answer.value.name }))
}
</script>

<template>
  <PageHead :title="t('pools.title')" :count="pools.data.value?.length">
    <UiButton v-if="canEdit" icon="plus" :kind="list.length ? 'soft' : 'primary'" @click="creating = true">{{ t('pools.create') }}</UiButton>
  </PageHead>
  <AsyncState :query="pools" :what="t('nav.pools')">
    <div v-if="!list.length" class="tp-scroll" :class="canEdit && suggestions.length ? 'empty-wrap' : 'middle'">
      <EmptyState icon="pool" :title="t('pools.emptyTitle')" :description="t('pools.emptyHint')" />
      <section v-if="canEdit && suggestions.length" class="quick">
        <h2>{{ t('pools.quickTitle') }}</h2>
        <div class="quick-grid">
          <div v-for="s in suggestions" :key="s.key" class="quick-card">
            <Tile :icon="s.icon" />
            <div class="quick-copy">
              <b class="tp-strong tp-ellipsis">{{ t('pools.defaultName', { tool: s.providerName ?? 'API' }) }}</b>
              <span class="tp-sub">{{ t('pools.quickMembers', { count: s.count, use: t(`pools.use.${s.use}`) }) }}</span>
            </div>
            <UiButton size="s" kind="primary" :loading="quickBusy === s.key" @click="createSuggested(s)">
              {{ t('pools.quickCreate') }}
            </UiButton>
          </div>
        </div>
      </section>
    </div>
    <div v-else class="pools">
      <aside class="rail">
        <SearchField v-if="list.length > FEW" v-model="search" :label="t('pools.search')" :placeholder="t('pools.searchHint')" class="pool-search" />
        <nav :aria-label="t('pools.title')" class="tp-scroll">
          <p v-if="!shown.length" class="tp-sub none">{{ t('pools.noMatch') }}</p>
          <CardGrid v-else :items="shown" :card="card" :current="current?.id" opens @open="(pool) => (chosen = pool.id)" />
        </nav>
      </aside>
      <PoolDetails v-if="current" :key="current.id" :pool="current" :now="now" />
    </div>
  </AsyncState>
  <NewPoolSheet v-model:open="creating" @created="(pool) => (chosen = pool.id)" />
</template>

<style scoped>
.middle {
  display: grid;
}

.empty-wrap {
  display: grid;
  align-content: start;
  gap: 20px;
  max-width: 820px;
}

.quick {
  display: grid;
  gap: 10px;
}

.quick h2 {
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  font-weight: 600;
}

.quick-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(290px, 100%), 1fr));
  gap: 12px;
}

.quick-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

.quick-copy {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.pools {
  display: grid;
  flex: 1;
  grid-template-columns: 268px minmax(0, 1fr);
  gap: 24px;
  min-height: 0;
  margin-top: 14px;
}

.rail {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}

.pool-search {
  width: 100%;
}

nav {
  display: grid;
  gap: 8px;
  align-content: start;
}

.none {
  padding: 12px 6px;
}

@container page (max-width: 56rem) {
  .pools {
    grid-template-columns: 214px minmax(0, 1fr);
    gap: 16px;
  }
}

@media (max-width: 760px) {
  .pools {
    display: block;
  }

  .rail {
    margin-bottom: 18px;
  }
}
</style>
