<script setup lang="ts">
import { IconPlus, IconSearch } from '@tabler/icons-vue'
import { NButton, NCheckbox, NEmpty, NInput, NSpin } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { createWork, useWorks } from '../api'
import WorkCard from '../components/WorkCard.vue'

const router = useRouter()
const { workspaceId, workspace, canEdit } = useWorkspace()
const q = ref('')
const archived = ref(false)
const works = useWorks(workspaceId, computed(() => ({ q: q.value, archived: archived.value })))
const items = computed(() => works.data.value?.items ?? [])
const creating = ref(false)

async function create() {
  creating.value = true
  try {
    const work = await createWork(workspaceId.value)
    await router.push({ name: 'editor', params: { workspaceId: workspaceId.value, workId: work.id } })
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <PageHeader title="作品" :trail="[workspace?.name ?? '', '内容']">
    <template #actions>
      <NButton v-if="canEdit" type="primary" :loading="creating" @click="create">
        <template #icon><IconPlus :size="18" stroke="1.8" /></template>
        新建作品
      </NButton>
    </template>
  </PageHeader>

  <div class="filters">
    <NInput v-model:value="q" placeholder="搜索标题或正文" clearable class="search">
      <template #prefix><IconSearch :size="16" stroke="1.6" /></template>
    </NInput>
    <NCheckbox v-model:checked="archived">只看已归档</NCheckbox>
    <span class="tp-muted count">{{ works.data.value?.total ?? 0 }} 篇</span>
  </div>

  <NSpin :show="works.isFetching.value && !items.length">
    <NEmpty
      v-if="works.isSuccess.value && !items.length"
      :description="q ? '没有找到匹配的作品' : archived ? '没有已归档的作品' : '还没有作品'"
    />
    <div class="grid">
      <WorkCard
        v-for="work in items"
        :key="work.id"
        :work="work"
        :workspace-id="workspaceId"
        :to="{ name: 'work', params: { workspaceId, workId: work.id } }"
      />
    </div>
  </NSpin>
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 16px;
  margin-bottom: 20px;
}

.search {
  width: 300px;
}

.count {
  margin-left: auto;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 20px;
}

@media (max-width: 760px) {
  .filters {
    margin-bottom: 12px;
  }

  .search {
    width: 100%;
  }

  .grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
}
</style>
