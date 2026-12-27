<script setup lang="ts">
import { computed } from 'vue'

import { releaseUrl } from '@/app/about'
import type { UpdateStatus } from '@/app/updates/useUpdates'
import { updateCommand } from '@/app/updates/view'
import { pickLanguage } from '@/shared/i18n'
import { locale, t } from '@/shared/i18n/text'
import { formatBytes } from '@/shared/lib/format'
import { renderLight } from '@/shared/lib/markdown'
import { openExternal } from '@/shared/lib/openExternal'
import CopyRow from '@/shared/ui/CopyRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/** What the new version brings, and how to install it where the app cannot do that by itself. */
const props = defineProps<{ status: UpdateStatus; inApp: boolean }>()

const latest = computed(() => props.status.latest)
const notes = computed(() => (latest.value ? (pickLanguage(latest.value.notes_by_language, locale.value) ?? latest.value.notes).trim() : ''))
const command = computed(() => updateCommand(props.status))
</script>

<template>
  <section v-if="latest" class="details" data-testid="update-details">
    <b class="tp-strong">{{ t('updates.whatsNew', { version: latest.version }) }}</b>
    <!-- eslint-disable-next-line vue/no-v-html -- renderLight escapes the text first -->
    <div v-if="notes" class="notes" v-html="renderLight(notes)" />
    <p v-else class="tp-sub">{{ t('updates.noNotes') }}</p>
    <UiButton kind="link" icon="open" @click="openExternal(releaseUrl(latest.version))">{{ t('updates.releasePage') }}</UiButton>

    <template v-if="command">
      <p class="tp-sub how">{{ t(`updates.how.${status.deployment}`) }}</p>
      <CopyRow :name="t('updates.command')" :value="command" multiline />
    </template>
    <template v-else-if="!inApp">
      <p class="tp-sub how">{{ t('updates.how.desktop') }}</p>
      <div class="installers">
        <UiButton v-for="d in status.downloads" :key="d.name" size="s" icon="down2" @click="openExternal(d.url)">
          {{ t(`updates.installer.${d.kind}`) }} · {{ formatBytes(d.size) }}
        </UiButton>
      </div>
    </template>
    <p v-if="status.database === 'postgresql'" class="tp-sub tp-warn how">{{ t('updates.postgres') }}</p>
    <p class="tp-sub how">{{ t('updates.keepsData') }}</p>
  </section>
</template>

<style scoped>
.details {
  --tp-inset: var(--tp-surface);

  margin-bottom: 14px;
  padding: 14px 16px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.notes {
  overflow-y: auto;
  max-height: 260px;
  margin: 6px 0 8px;
  color: var(--tp-text-muted);
  line-height: 1.65;
}

.notes :deep(ul),
.notes :deep(ol) {
  padding-left: 20px;
  list-style: revert;
}

.how {
  margin: 12px 0 6px;
}

.installers {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
