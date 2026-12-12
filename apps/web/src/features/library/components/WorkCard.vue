<script setup lang="ts">
import { NTag } from 'naive-ui'
import { computed, ref } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

import { assetUrl } from '@/features/media/api'
import { formatTime } from '@/shared/lib/format'

import type { WorkSummary } from '../api'

const props = defineProps<{ work: WorkSummary; workspaceId: string; to: RouteLocationRaw }>()
const coverBroken = ref(false)
const cover = computed(() =>
  props.work.cover_asset_id && !coverBroken.value ? assetUrl(props.workspaceId, props.work.cover_asset_id) : null,
)
const title = computed(() => props.work.title || '未命名作品')
</script>

<template>
  <RouterLink :to="to" class="work-card" :data-work-title="title">
    <div class="cover">
      <img v-if="cover" :src="cover" alt="" loading="lazy" @error="coverBroken = true" />
      <span v-else class="initial" aria-hidden="true">{{ title.slice(0, 1) }}</span>
    </div>
    <div class="body">
      <h3 :class="{ untitled: !work.title }">{{ title }}</h3>
      <p class="summary">{{ work.summary || '还没有正文' }}</p>
      <div class="meta">
        <span>{{ formatTime(work.updated_at) }}更新</span>
        <span>{{ work.revision_count }} 个修订</span>
        <NTag v-if="work.archived" size="small" :bordered="false">已归档</NTag>
      </div>
    </div>
  </RouterLink>
</template>

<style scoped>
.work-card {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  border: 1px solid var(--tp-border);
  color: inherit;
  text-decoration: none;
  transition: transform 0.15s ease, border-color 0.15s ease;
}

.work-card:focus-visible {
  transform: translateY(-2px);
  border-color: var(--tp-primary);
  outline: none;
}

/* Touch screens keep :hover on the last tapped card, so only real pointers get it. */
@media (hover: hover) {
  .work-card:hover {
    transform: translateY(-2px);
    border-color: var(--tp-primary);
  }
}

.cover {
  display: grid;
  place-items: center;
  aspect-ratio: 16 / 9;
  background: linear-gradient(135deg, var(--tp-primary-soft), var(--tp-secondary-soft));
}

.cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.initial {
  font-size: 40px;
  font-weight: 700;
  color: var(--tp-primary);
}

.body {
  display: grid;
  gap: 6px;
  padding: 14px 16px 16px;
}

h3 {
  margin: 0;
  overflow: hidden;
  font-size: 16px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

h3.untitled {
  color: var(--tp-text-muted);
}

.summary {
  display: -webkit-box;
  height: 2.9em;
  margin: 0;
  overflow: hidden;
  font-size: 13px;
  line-height: 1.45;
  color: var(--tp-text-muted);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  font-size: 12px;
  color: var(--tp-text-muted);
}

/* Phones: a list row with the cover as a thumbnail, so a screen shows several works. */
@media (max-width: 760px) {
  .work-card {
    flex-direction: row;
    align-items: stretch;
  }

  .work-card:hover,
  .work-card:focus-visible {
    transform: none;
  }

  .cover {
    flex: none;
    width: 96px;
    aspect-ratio: auto;
  }

  .initial {
    font-size: 30px;
  }

  .body {
    flex: 1;
    min-width: 0;
    gap: 4px;
    padding: 12px 14px;
  }
}
</style>
