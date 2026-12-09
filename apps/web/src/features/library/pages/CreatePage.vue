<script setup lang="ts">
import { IconPencilPlus } from '@tabler/icons-vue'
import { NButton, NCard, NEmpty } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { createWork, useWorks } from '../api'
import WorkCard from '../components/WorkCard.vue'

const router = useRouter()
const { workspaceId, workspace, canEdit } = useWorkspace()
const recent = useWorks(workspaceId, { limit: 6 })
const items = computed(() => recent.data.value?.items ?? [])
const creating = ref(false)

async function start() {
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
  <PageHeader title="创作" :trail="[workspace?.name ?? '', '创作']" />

  <NCard class="start">
    <div class="start-body">
      <span class="tp-badge" style="background: var(--tp-primary-soft); color: var(--tp-primary)">
        <IconPencilPlus :size="24" stroke="1.6" />
      </span>
      <div class="text">
        <h2>写一篇新作品</h2>
        <p class="tp-muted">
          图文编辑器会自动保存草稿；点「保存」或离开编辑器时记下一个修订，之后可以随时查看、恢复或导出。不需要平台账号，也不需要联网。
        </p>
      </div>
      <NButton v-if="canEdit" type="primary" size="large" :loading="creating" @click="start">新建作品</NButton>
    </div>
  </NCard>

  <h2 class="section">继续编辑</h2>
  <NEmpty v-if="recent.isSuccess.value && !items.length" description="还没有作品" />
  <div class="grid">
    <WorkCard
      v-for="work in items"
      :key="work.id"
      :work="work"
      :workspace-id="workspaceId"
      :to="{ name: canEdit ? 'editor' : 'work', params: { workspaceId, workId: work.id } }"
    />
  </div>
</template>

<style scoped>
.start-body {
  display: flex;
  align-items: center;
  gap: 20px;
}

.text {
  flex: 1;
}

h2 {
  margin: 0 0 4px;
  font-size: 18px;
}

.text p {
  margin: 0;
}

.section {
  margin: 32px 0 16px;
  font-size: 16px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 20px;
}

@media (max-width: 720px) {
  .start-body {
    flex-wrap: wrap;
  }
}
</style>
