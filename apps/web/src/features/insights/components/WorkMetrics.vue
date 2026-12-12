<script setup lang="ts">
import { platformById, usePlatforms } from '@/features/variants/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'

import type { WorkInsight } from '../api'
import { METRICS, sumOf } from '../metrics'
import MetricValue from './MetricValue.vue'

/** A work's platform metrics: each platform version's posts summed, then each post (account). */
const props = defineProps<{ work: WorkInsight; workspaceId: string }>()
const platforms = usePlatforms(() => props.workspaceId)
const nameOf = (id: string) => platformById(platforms.data.value, id)?.name ?? id
const shortOf = (id: string) => platformById(platforms.data.value, id)?.short ?? id.slice(0, 1)
</script>

<template>
  <div class="tp-table-scroll">
    <table class="breakdown" data-testid="work-metrics">
      <thead>
        <tr>
          <th>平台稿 / 账号</th>
          <th v-for="m in METRICS" :key="m.key" class="num">{{ m.label }}</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="v in work.variants" :key="`${v.document_id}-${v.platform}`">
          <tr class="variant" data-testid="work-metrics-variant">
            <td>
              <PlatformBadge :short="shortOf(v.platform)" :name="`${nameOf(v.platform)}平台稿`" size="small" />
              <span class="tp-muted small"> · {{ v.posts.length }} 条发布</span>
            </td>
            <td v-for="m in METRICS" :key="m.key" class="num"><MetricValue :sum="sumOf(v.metrics, m.key)" source /></td>
          </tr>
          <tr v-for="p in v.posts" :key="p.job_id" class="post" data-testid="work-metrics-post">
            <td>
              <RouterLink :to="{ name: 'publish', params: { workspaceId }, query: { job: p.job_id } }">{{ p.account_name }}</RouterLink>
            </td>
            <td v-for="m in METRICS" :key="m.key" class="num"><MetricValue :sum="sumOf(p.metrics, m.key)" source /></td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.breakdown {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.breakdown th {
  padding: 4px 8px;
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}

.breakdown td {
  padding: 4px 8px;
  vertical-align: top;
}

.breakdown .num {
  text-align: right;
}

.post td:first-child {
  padding-left: 28px;
}

.variant td {
  border-top: 1px dashed var(--tp-border);
}

.small {
  font-size: 12px;
}
</style>
