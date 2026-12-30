<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { usePools } from '../api'
import NewPoolSheet from '../components/NewPoolSheet.vue'
import PoolCard from '../components/PoolCard.vue'
import PoolDetails from '../components/PoolDetails.vue'

/** Accounts that stand in for each other: pick a pool at the left, see and change it at the right. */
const { allowed } = useWorkspace()
const canEdit = computed(() => allowed('pools.manage'))
const pools = usePools()
const now = useNow()
const chosen = useQueryParam('id')
const creating = ref(false)
const search = ref('')

const list = computed(() => pools.data.value ?? [])
const shown = computed(() => {
  const words = search.value.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return list.value
  return list.value.filter((p) => words.every((w) => [p.name, p.provider ?? ''].join(' ').toLowerCase().includes(w)))
})
const current = computed(() => shown.value.find((p) => p.id === chosen.value) ?? shown.value[0] ?? list.value[0])
</script>

<template>
  <PageHead :title="t('pools.title')" :count="pools.data.value?.length">
    <UiButton v-if="canEdit" icon="plus" :kind="list.length ? 'soft' : 'primary'" @click="creating = true">{{ t('pools.create') }}</UiButton>
  </PageHead>
  <AsyncState :query="pools" :what="t('nav.pools')">
    <EmptyState v-if="!list.length" icon="pool" :title="t('pools.emptyTitle')" :description="t('pools.emptyHint')">
      <UiButton v-if="canEdit" kind="primary" icon="plus" @click="creating = true">{{ t('pools.create') }}</UiButton>
    </EmptyState>
    <div v-else class="pools">
      <aside class="rail">
        <SearchField v-if="list.length > 1" v-model="search" :label="t('pools.search')" :placeholder="t('pools.searchHint')" class="pool-search" />
        <nav :aria-label="t('pools.title')" class="tp-scroll">
          <p v-if="!shown.length" class="tp-sub none">{{ t('pools.noMatch') }}</p>
          <PoolCard v-for="pool in shown" :key="pool.id" :pool="pool" :current="pool.id === current?.id" @click="chosen = pool.id" />
        </nav>
      </aside>
      <PoolDetails v-if="current" :key="current.id" :pool="current" :now="now" />
    </div>
  </AsyncState>
  <NewPoolSheet v-model:open="creating" @created="(pool) => (chosen = pool.id)" />
</template>

<style scoped>
.pools {
  display: grid;
  flex: 1;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 26px;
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
    grid-template-columns: 210px minmax(0, 1fr);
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
