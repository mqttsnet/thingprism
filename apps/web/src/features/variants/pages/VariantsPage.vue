<script setup lang="ts">
import { IconSearch } from '@tabler/icons-vue'
import { NButton, NCard, NEmpty, NInput, NRadioButton, NRadioGroup, NSpin, NSwitch } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { assetUrl } from '@/features/media/api'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { platformById, usePlatforms, useVariants } from '../api'
import PlatformBadge from '../components/PlatformBadge.vue'
import VariantStatus from '../components/VariantStatus.vue'

/** Every platform version in the workspace, with what needs a look first. */
const route = useRoute()
const router = useRouter()
const { workspaceId, workspace } = useWorkspace()
const platforms = usePlatforms(workspaceId)

const platform = ref<string>(String(route.query.platform ?? ''))
const attention = ref(route.query.attention === '1')
const q = ref('')
const filter = computed(() => ({ platform: platform.value || null, attention: attention.value, q: q.value }))
const variants = useVariants(workspaceId, filter)
watch([platform, attention], () =>
  router.replace({ query: { ...(platform.value ? { platform: platform.value } : {}), ...(attention.value ? { attention: '1' } : {}) } }),
)
const items = computed(() => variants.data.value?.items ?? [])
const formatLabel = (id: string, kind: string) =>
  platformById(platforms.data.value, id)?.formats.find((f) => f.kind === kind)?.label ?? kind
</script>

<template>
  <PageHeader title="平台稿" :trail="[workspace?.name ?? '', '内容']" description="每篇作品在各平台的版本。母稿更新或不符合平台规则的会标出来。" />

  <NCard class="filters" size="small">
    <div class="bar">
      <NRadioGroup v-model:value="platform" size="small" name="platform">
        <NRadioButton value="">全部平台</NRadioButton>
        <NRadioButton v-for="p in platforms.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</NRadioButton>
      </NRadioGroup>
      <label class="switch">
        <NSwitch v-model:value="attention" size="small" aria-label="只看需要处理的" />
        只看需要处理的
      </label>
      <NInput v-model:value="q" size="small" clearable placeholder="搜索标题或作品" class="search">
        <template #prefix><IconSearch :size="16" /></template>
      </NInput>
    </div>
  </NCard>

  <NSpin :show="variants.isPending.value">
    <NEmpty
      v-if="variants.isSuccess.value && !items.length"
      :description="attention ? '没有需要处理的平台稿' : '还没有平台稿'"
      class="empty"
    >
      <template #extra>
        <p v-if="!attention" class="tp-muted hint">打开一篇作品，在「平台稿」里选择要发布的平台；也可以在编辑器顶部点「+ 平台稿」。</p>
        <RouterLink :to="{ name: 'works', params: { workspaceId } }"><NButton secondary>去作品</NButton></RouterLink>
      </template>
    </NEmpty>
    <div v-else class="grid">
      <RouterLink
        v-for="item in items"
        :key="item.document_id"
        class="card"
        data-testid="variant-row"
        :data-platform="item.platform"
        :to="{ name: 'variant-editor', params: { workspaceId, workId: item.work_id, documentId: item.document_id } }"
      >
        <div class="thumb">
          <img v-if="item.cover_asset_id" :src="assetUrl(workspaceId, item.cover_asset_id)" alt="" loading="lazy" />
        </div>
        <div class="info">
          <PlatformBadge
            size="small"
            :short="platformById(platforms.data.value, item.platform)?.short ?? '?'"
            :name="`${platformById(platforms.data.value, item.platform)?.name ?? item.platform} · ${formatLabel(item.platform, item.format)}`"
          />
          <strong class="title">{{ item.title || '（无标题）' }}</strong>
          <p class="excerpt tp-muted">{{ item.excerpt || '（正文为空）' }}</p>
          <div class="meta">
            <VariantStatus :behind="item.behind" :errors="item.errors" :warnings="item.warnings" />
          </div>
          <p class="work tp-muted">来自《{{ item.work_title || '未命名作品' }}》 · {{ formatTime(item.updated_at) }}</p>
        </div>
      </RouterLink>
    </div>
  </NSpin>
</template>

<style scoped>
.filters {
  margin-bottom: 16px;
}

.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 20px;
}

.switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.search {
  width: 220px;
  margin-left: auto;
}

.hint {
  max-width: 420px;
  margin: 0 auto 12px;
  font-size: 13px;
}

.empty {
  margin-top: 48px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 12px;
}

.card {
  display: flex;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  color: inherit;
  text-decoration: none;
}

.card:hover {
  border-color: var(--tp-primary);
}

.thumb {
  flex: none;
  width: 72px;
  height: 96px;
  overflow: hidden;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.info {
  display: grid;
  align-content: start;
  gap: 4px;
  min-width: 0;
  font-size: 13px;
}

.title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.excerpt {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  font-size: 12px;
}

.work {
  margin: 0;
  font-size: 12px;
}
</style>
