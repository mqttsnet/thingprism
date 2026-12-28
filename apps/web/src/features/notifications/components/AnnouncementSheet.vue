<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import { useLast } from '@/shared/lib/useLast'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { openLink, type Announcement } from '../api'

/** An announcement everybody has to see: it stays until it is acknowledged. */
const props = defineProps<{ announcement: Announcement | undefined; workspaceId: string }>()
const emit = defineEmits<{ acknowledge: [] }>()

const router = useRouter()
const shown = useLast(() => props.announcement)
const open = computed(() => !!props.announcement)

function follow() {
  const link = shown.value?.link
  emit('acknowledge')
  if (link) openLink(router, link, props.workspaceId)
}
</script>

<template>
  <Sheet
    :open="open"
    locked
    :title="shown?.title"
    :description="shown ? `${shown.author_name} · ${dateTimeText(shown.starts_at)}` : undefined"
    :width="520"
    data-testid="announcement-popup"
  >
    <p v-if="shown?.body" class="body">{{ shown.body }}</p>
    <template #footer>
      <div class="answers">
        <UiButton v-if="shown?.link" wide @click="follow">{{ shown.link_label || t('notifications.viewDetails') }}</UiButton>
        <UiButton kind="primary" wide data-testid="announcement-acknowledge" @click="emit('acknowledge')">
          {{ t('notifications.relay.acknowledge') }}
        </UiButton>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
.body {
  margin-top: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
}

.answers {
  display: grid;
  grid-auto-columns: 1fr;
  grid-auto-flow: column;
  gap: 8px;
}
</style>
