<script setup lang="ts">
import { IconCpu, IconMessagePlus } from '@tabler/icons-vue'
import { NButton, NSkeleton } from 'naive-ui'

import { useWorkspace } from '@/app/useWorkspace'

import { useAIStatus } from '../api'

/** 工作台 panel: whether the assistant is ready, with which model, and a way in. */
const props = defineProps<{ workspaceId: string }>()
const { isAdmin } = useWorkspace()
const status = useAIStatus(() => props.workspaceId)
</script>

<template>
  <NSkeleton v-if="status.isPending.value" text :repeat="3" />
  <div v-else-if="status.data.value?.available" class="ready" data-testid="assistant-card">
    <p class="model"><IconCpu :size="18" stroke="1.6" /> {{ status.data.value.model }}</p>
    <p class="tp-muted">{{ status.data.value.provider_name }} · 可选 {{ status.data.value.choices?.length ?? 1 }} 个模型</p>
    <NButton type="primary" secondary block @click="$router.push({ name: 'assistant', params: { workspaceId }, query: { new: String(Date.now()) } })">
      <template #icon><IconMessagePlus :size="18" /></template>
      新建对话
    </NButton>
  </div>
  <div v-else class="ready" data-testid="assistant-card">
    <p class="tp-muted">{{ status.data.value?.message }}</p>
    <NButton v-if="isAdmin" type="primary" block @click="$router.push({ name: 'settings-models', params: { workspaceId } })">
      接入模型
    </NButton>
  </div>
</template>

<style scoped>
.ready {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

p {
  margin: 0;
}

.model {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  font-weight: 600;
  color: var(--tp-text);
  overflow-wrap: anywhere;
}
</style>
