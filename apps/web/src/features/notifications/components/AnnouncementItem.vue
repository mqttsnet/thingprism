<script setup lang="ts">
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import { dateTimeText, sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { openLink, type Announcement } from '../api'
import { LEVEL_TONES } from '../levels'
import { useLiveNotifications } from '../live'

/** One announcement as its readers see it. */
const props = defineProps<{ announcement: Announcement; workspaceId: string }>()
const live = useLiveNotifications()
const router = useRouter()
const now = useNow()

function follow() {
  void live.readAnnouncement(props.announcement.id)
  openLink(router, props.announcement.link, props.workspaceId)
}
</script>

<template>
  <article class="announcement" data-testid="announcement">
    <header>
      <StatusDot :tone="LEVEL_TONES[announcement.level]" />
      <b class="tp-strong">{{ announcement.title }}</b>
      <Icon v-if="announcement.pinned" name="pin" :size="16" class="tp-muted" />
      <span v-if="!announcement.read" class="new">{{ t('notifications.item.new') }}</span>
    </header>
    <p v-if="announcement.body" class="body">{{ announcement.body }}</p>
    <footer>
      <span class="tp-sub" :title="dateTimeText(announcement.starts_at)">
        {{ announcement.scope === 'system' ? t('notifications.systemAnnouncement') : announcement.author_name }} ·
        {{ sinceText(announcement.starts_at, now) }}
        <template v-if="announcement.ends_at"> · {{ t('notifications.until', { time: dateTimeText(announcement.ends_at) }) }}</template>
      </span>
      <UiButton v-if="!announcement.read" kind="link" @click="live.readAnnouncement(announcement.id)">{{ t('notifications.item.markRead') }}</UiButton>
      <UiButton v-if="announcement.link" size="s" @click="follow">{{ announcement.link_label || t('notifications.viewDetails') }}</UiButton>
    </footer>
  </article>
</template>

<style scoped>
.announcement {
  display: grid;
  gap: 6px;
  margin-bottom: 8px;
  padding: 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

header,
footer {
  --tp-inset: var(--tp-surface);

  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}

.new {
  padding: 0 7px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-primary);
  color: var(--tp-on-primary);
  font-size: 11px;
}

.body {
  line-height: 1.65;
  white-space: pre-wrap;
}

footer .tp-sub {
  flex: 1;
}
</style>
