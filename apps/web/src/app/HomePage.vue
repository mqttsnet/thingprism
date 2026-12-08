<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { NCard, NDescriptions, NDescriptionsItem, NSpin, NTag } from 'naive-ui'
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { api, unwrap } from '@/shared/api/client'

import { useSession } from './auth/session'

const ROLE_LABELS: Record<string, string> = {
  owner: '所有者',
  admin: '管理员',
  operator: '运营',
  editor: '编辑',
  viewer: '只读',
}

const route = useRoute()
const session = useSession()
const workspace = computed(() => session.workspaces.find((w) => w.id === route.params.workspaceId))
const health = useQuery({ queryKey: ['health'], queryFn: () => unwrap(api.GET('/api/health')) })
</script>

<template>
  <NCard :title="workspace?.name" style="max-width: 720px">
    <NDescriptions :column="1" label-placement="left">
      <NDescriptionsItem label="我的角色">
        <NTag size="small" type="success">{{ ROLE_LABELS[workspace?.role ?? ''] ?? workspace?.role }}</NTag>
      </NDescriptionsItem>
      <NDescriptionsItem label="服务版本">
        <NSpin v-if="health.isPending.value" size="small" />
        <template v-else-if="health.data.value">
          {{ health.data.value.version }}（{{ health.data.value.commit }}）
        </template>
      </NDescriptionsItem>
      <NDescriptionsItem label="数据库">
        <template v-if="health.data.value">
          {{ health.data.value.database }} · schema {{ health.data.value.schema_revision }}
        </template>
      </NDescriptionsItem>
    </NDescriptions>
  </NCard>
</template>
