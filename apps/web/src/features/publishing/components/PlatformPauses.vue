<script setup lang="ts">
import { IconPlayerPlay } from '@tabler/icons-vue'
import { NAlert, NButton, useDialog, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

import { resumePlatform, usePlatformPauses, useRefreshJobs, type PlatformPause } from '../api'

/**
 * Platforms whose publishing queue is paused in this workspace: why, since when, how many posts wait,
 * and (for admins) a way to resume. Shown on the publishing and accounts pages.
 */
const props = defineProps<{ platform?: string | null }>()
const { t } = useI18n()
const { workspaceId, has, allowed } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshJobs()
const pauses = usePlatformPauses(workspaceId, () => has('publishing'))
const shown = computed(() => (pauses.data.value ?? []).filter((p) => !props.platform || p.platform === props.platform))
const canResume = computed(() => allowed('publishing.queues'))
const busy = ref<string | null>(null)

function why(pause: PlatformPause) {
  if (pause.reason === 'page_changed') return t('publishing.pauses.page_changed', { step: pause.step ?? '' })
  return pause.paused_by_name ? t('publishing.pauses.manual', { name: pause.paused_by_name }) : t('publishing.pauses.manualBySomeone')
}

function resume(pause: PlatformPause) {
  dialog.warning({
    title: t('publishing.pauses.resumeTitle', { platform: pause.platform_name }),
    content: t('publishing.pauses.resumeText', { count: pause.waiting }),
    positiveText: t('publishing.pauses.resume'),
    negativeText: t('publishing.pauses.cancel'),
    onPositiveClick: async () => {
      busy.value = pause.platform
      try {
        await resumePlatform(workspaceId.value, pause.platform)
        message.success(t('publishing.pauses.resumed', { platform: pause.platform_name }))
      } catch (error) {
        message.error(errorText(error, t('publishing.pauses.failed')))
      } finally {
        busy.value = null
        await refresh()
      }
    },
  })
}
</script>

<template>
  <div v-if="shown.length" class="pauses" data-testid="platform-pauses">
    <NAlert
      v-for="pause in shown"
      :key="pause.platform"
      :type="pause.reason === 'page_changed' ? 'error' : 'warning'"
      :title="t('publishing.pauses.title', { platform: pause.platform_name })"
      :data-platform="pause.platform"
    >
      <div class="body">
        <div class="text">
          <strong>{{ why(pause) }}</strong>
          <span class="tp-muted"> · {{ t('publishing.pauses.since', { time: formatDateTime(pause.paused_at) }) }}</span>
          <p v-if="pause.message" class="line">{{ pause.message }}</p>
          <p class="line tp-muted">
            {{ pause.waiting ? t('publishing.pauses.waiting', { count: pause.waiting }) : t('publishing.pauses.none') }}
            {{ t('publishing.pauses.hint') }}
          </p>
        </div>
        <NButton
          v-if="canResume"
          size="small"
          type="primary"
          :loading="busy === pause.platform"
          data-testid="resume-platform"
          @click="resume(pause)"
        >
          <template #icon><IconPlayerPlay :size="14" /></template>
          {{ t('publishing.pauses.resume') }}
        </NButton>
      </div>
    </NAlert>
  </div>
</template>

<style scoped>
.pauses {
  display: grid;
  gap: 8px;
  margin-bottom: 12px;
}

.body {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.text {
  flex: 1;
  min-width: 0;
}

.line {
  margin: 4px 0 0;
  font-size: 13px;
}
</style>
