<script setup lang="ts">
import { IconPin } from '@tabler/icons-vue'
import { NButton, NTag } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { formatDateTime, formatTime } from '@/shared/lib/format'

import { LEVELS, openLink, type Announcement } from '../api'
import { useLiveNotifications } from '../live'

/** One announcement as its readers see it; opening it marks it read. */
const props = defineProps<{ announcement: Announcement; workspaceId: string; clamp?: boolean }>()
const live = useLiveNotifications()
const router = useRouter()
const expanded = ref(!props.clamp)

const long = computed(() => props.announcement.body.length > 140 || props.announcement.body.split('\n').length > 3)

function toggle() {
  expanded.value = !expanded.value
  void live.readAnnouncement(props.announcement.id)
}

function follow() {
  void live.readAnnouncement(props.announcement.id)
  openLink(router, props.announcement.link, props.workspaceId)
}
</script>

<template>
  <article class="announcement" :class="[announcement.level, { unread: !announcement.read }]" data-testid="announcement">
    <header>
      <IconPin v-if="announcement.pinned" :size="15" class="pin" aria-label="置顶" />
      <strong>{{ announcement.title }}</strong>
      <NTag v-if="announcement.level !== 'info'" size="tiny" :type="LEVELS[announcement.level].tone" :bordered="false">
        {{ LEVELS[announcement.level].label }}
      </NTag>
      <span v-if="!announcement.read" class="new">新</span>
    </header>
    <p v-if="announcement.body" class="body" :class="{ clamp: !expanded }">{{ announcement.body }}</p>
    <footer>
      <span class="tp-muted" :title="formatDateTime(announcement.starts_at)">
        {{ announcement.scope === 'system' ? '系统公告' : announcement.author_name }} · {{ formatTime(announcement.starts_at) }}
        <template v-if="announcement.ends_at"> · 至 {{ formatDateTime(announcement.ends_at) }}</template>
      </span>
      <span class="links">
        <NButton v-if="clamp && long" text size="tiny" @click="toggle">{{ expanded ? '收起' : '展开' }}</NButton>
        <NButton v-if="announcement.link" text type="primary" size="tiny" @click="follow">
          {{ announcement.link_label || '查看详情' }}
        </NButton>
        <NButton v-if="!announcement.read" text size="tiny" @click="live.readAnnouncement(announcement.id)">标为已读</NButton>
      </span>
    </footer>
  </article>
</template>

<style scoped>
.announcement {
  display: grid;
  gap: 6px;
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-left: 3px solid var(--tp-info);
  border-radius: var(--tp-radius);
}

.announcement.success {
  border-left-color: var(--tp-success);
}

.announcement.warning {
  border-left-color: var(--tp-warning);
}

.announcement.error {
  border-left-color: var(--tp-error);
}

header {
  display: flex;
  align-items: center;
  gap: 6px;
}

header strong {
  font-size: 14px;
}

.pin {
  color: var(--tp-primary);
}

.new {
  padding: 0 6px;
  border-radius: 8px;
  background: var(--tp-primary);
  color: #fff;
  font-size: 11px;
  line-height: 16px;
}

.body {
  margin: 0;
  white-space: pre-wrap;
  line-height: 1.65;
  font-size: 13px;
}

.body.clamp {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 12px;
  font-size: 12px;
}

.links {
  display: inline-flex;
  gap: 12px;
}
</style>
