<script setup lang="ts">
import { IconDownload } from '@tabler/icons-vue'
import { useQuery } from '@tanstack/vue-query'
import { NButton, NCard, NDescriptions, NDescriptionsItem, NSkeleton, NTag } from 'naive-ui'
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { api, unwrap } from '@/shared/api/client'
import { download } from '@/shared/lib/download'

const { workspaceId, isAdmin } = useWorkspace()
const health = useQuery({ queryKey: ['health'], queryFn: () => unwrap(api.GET('/api/health')) })
const pending = computed(() => health.data.value?.status === 'migration_pending')

function exportDiagnostics() {
  download(`/api/workspaces/${workspaceId.value}/diagnostics`)
}
</script>

<template>
  <div class="about">
    <NCard title="运行状态">
      <NSkeleton v-if="health.isPending.value" text :repeat="4" />
      <NDescriptions v-else-if="health.data.value" :column="1" label-placement="left" bordered>
        <NDescriptionsItem label="版本">{{ health.data.value.version }}</NDescriptionsItem>
        <NDescriptionsItem label="提交">{{ health.data.value.commit }}</NDescriptionsItem>
        <NDescriptionsItem label="数据库">{{ health.data.value.database }}</NDescriptionsItem>
        <NDescriptionsItem label="数据结构版本">
          {{ health.data.value.schema_revision }}
          <NTag v-if="pending" size="small" type="warning" round>待升级到 {{ health.data.value.schema_head }}</NTag>
        </NDescriptionsItem>
      </NDescriptions>
    </NCard>

    <NCard v-if="isAdmin" title="诊断包" data-testid="diagnostics">
      <p>遇到问题需要求助时，导出诊断包发给维护者。它是一个 zip，里面都是可以直接打开查看的文本：</p>
      <ul>
        <li>版本、运行环境和影响行为的设置</li>
        <li>本工作区各类数据的条数，执行节点、平台账号和近 30 天发布结果的统计</li>
        <li>服务最近的警告和错误</li>
      </ul>
      <p class="tp-muted">
        不包含 Cookie 和登录状态、API Key、代理密码、令牌，也不包含作品内容、账号名称、成员信息；日志里的网址、邮箱和 IP 会被隐去。
      </p>
      <NButton type="primary" secondary @click="exportDiagnostics">
        <template #icon><IconDownload :size="16" /></template>
        导出诊断包
      </NButton>
    </NCard>
  </div>
</template>

<style scoped>
.about {
  display: grid;
  gap: 16px;
}

p {
  margin: 0 0 8px;
}

ul {
  margin: 0 0 8px;
  padding-left: 20px;
}

li {
  margin: 2px 0;
}
</style>
