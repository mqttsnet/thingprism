<script setup lang="ts">
import { NAlert, NButton } from 'naive-ui'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { LEVELS, openLink } from '../api'
import { useLiveNotifications } from '../live'

/** Unread announcements shown as a banner, above every page until closed. */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const router = useRouter()

const banners = computed(() => live.announcements.filter((a) => a.display === 'banner' && !a.read).slice(0, 3))
</script>

<template>
  <NAlert
    v-for="a in banners"
    :key="a.id"
    :type="LEVELS[a.level].tone"
    :title="a.title"
    closable
    data-testid="announcement-banner"
    @close="live.readAnnouncement(a.id)"
  >
    <div class="body">
      <span v-if="a.body">{{ a.body }}</span>
      <NButton v-if="a.link" text type="primary" size="small" @click="openLink(router, a.link, props.workspaceId)">
        {{ a.link_label || '查看详情' }}
      </NButton>
    </div>
  </NAlert>
</template>

<style scoped>
.body {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 12px;
  white-space: pre-line;
}
</style>
