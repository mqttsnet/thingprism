<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import Banner from '@/shared/ui/Banner.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { openLink } from '../api'
import { useLiveNotifications } from '../live'

/** Unread announcements shown above every page until they are closed. */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const router = useRouter()

const AT_ONCE = 3
const banners = computed(() => live.announcements.filter((a) => a.display === 'banner' && !a.read).slice(0, AT_ONCE))
</script>

<template>
  <Banner v-for="a in banners" :key="a.id" icon="file" class="announcement" role="status" data-testid="announcement-banner">
    <b>{{ a.title }}</b>
    <span v-if="a.body" class="tp-sub"> {{ a.body }}</span>
    <template #action>
      <UiButton v-if="a.link" size="s" @click="openLink(router, a.link, props.workspaceId)">{{ a.link_label || t('notifications.viewDetails') }}</UiButton>
      <IconButton icon="x" :label="t('common.close')" @click="live.readAnnouncement(a.id)" />
    </template>
  </Banner>
</template>

<style scoped>
.announcement {
  flex: none;
  margin-bottom: 10px;
}
</style>
