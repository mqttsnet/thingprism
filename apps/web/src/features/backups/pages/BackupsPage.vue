<script setup lang="ts">
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatBytes } from '@/shared/lib/format'
import { dateTimeText, sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import { confirm } from '@/shared/ui/dialogs'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useBackupApi, useBackups, type Backup } from '../api'
import CommandSheet from '../components/CommandSheet.vue'
import DownloadSheet from '../components/DownloadSheet.vue'
import RestoreSheet from '../components/RestoreSheet.vue'

/** 备份: made by itself every day; one can be made now, taken away locked, and put back. */
const query = useBackups()
const api = useBackupApi()
const now = useNow()

const data = computed(() => query.data.value)
/** One made by hand counts as well; what was uploaded or left by an upgrade does not. */
const latest = computed(() => data.value?.items.find((i) => i.kind === 'daily' || i.kind === 'manual'))
const last = computed(() => data.value?.last_restore)

const making = ref(false)
async function make() {
  making.value = true
  if (await attempt(api.make(), t('common.failed'))) toastDone(t('backups.made'))
  making.value = false
}

const downloading = ref<Backup | null>(null)
const restoring = ref<{ name: string; locked: boolean } | null>(null)
const byCommand = ref<Backup | null>(null)

const input = ref<HTMLInputElement | null>(null)
const uploading = ref(false)
async function onPick(event: Event) {
  const element = event.target as HTMLInputElement
  const file = element.files?.[0]
  element.value = ''
  if (!file) return
  uploading.value = true
  const answer = await attempt(api.upload(file), t('common.failed'))
  uploading.value = false
  if (answer) restoring.value = answer.value
}

async function remove(item: Backup) {
  const sure = await confirm({
    title: t('backups.removeTitle'),
    description: t('backups.removeText', { date: dateTimeText(item.at) }),
    action: t('backups.remove'),
  })
  if (sure && (await attempt(api.remove(item.name), t('common.failed')))) toastDone(t('backups.removed'))
}

function menu(item: Backup): MenuAction[] {
  const readable = item.kind !== 'before_upgrade' && item.name.endsWith('.tar.gz')
  return [
    ...(readable ? [{ key: 'download', icon: 'down2', label: t('backups.download'), run: () => (downloading.value = item) }] : []),
    ...(readable && data.value?.can_restore
      ? [{ key: 'restore', icon: 'back', label: t('backups.restore'), run: () => (restoring.value = { name: item.name, locked: false }) }]
      : []),
    ...(readable && data.value?.restore_by_command.length
      ? [{ key: 'restore', icon: 'back', label: t('backups.restore'), run: () => (byCommand.value = item) }]
      : []),
    { key: 'remove', icon: 'trash', label: t('backups.remove'), run: () => void remove(item) },
  ]
}
</script>

<template>
  <AsyncState :query="query" :what="t('backups.title')">
    <template v-if="data">
      <Banner v-if="last" :icon="last.ok ? 'check' : 'warn'">
        <b>{{ last.ok ? t('backups.restoredFrom', { date: last.made_at ? dateTimeText(last.made_at) : '' }) : t('backups.notRestored') }}</b>
        <br />
        <span class="tp-sub">{{ last.ok ? t('backups.restoredAt', { when: sinceText(last.at, now) }) : last.text }}</span>
      </Banner>
      <SettingRow :title="t('backups.automatic')" :description="t('backups.automaticHint', { hour: data.hour, days: data.keep_days })" icon="box">
        <UiSwitch
          :model-value="data.automatic"
          :label="t('backups.automatic')"
          @update:model-value="(on) => attempt(api.setAutomatic(on), t('common.failed'))"
        />
      </SettingRow>
      <SettingRow :title="data.problem ? t('backups.failed') : t('backups.last')" :icon="data.problem ? 'warn' : 'clock'">
        <template #description>
          <span v-if="data.problem" class="tp-warn">{{ reasonText(data.problem) }}</span>
          <template v-else>{{ latest ? `${sinceText(latest.at, now)} · ${formatBytes(latest.size)}` : t('backups.never') }}</template>
        </template>
        <UiButton :loading="making" @click="make">{{ t(making ? 'backups.making' : 'backups.now') }}</UiButton>
      </SettingRow>
      <SettingRow :title="t('backups.fromFile')" icon="down2">
        <template #description>{{ data.restore_problem ? reasonText(data.restore_problem) : t('backups.fromFileHint') }}</template>
        <UiButton v-if="data.can_restore" :loading="uploading" @click="input?.click()">{{ t('backups.choose') }}</UiButton>
        <input ref="input" type="file" accept=".tpb,.gz" class="tp-visually-hidden" tabindex="-1" :aria-label="t('backups.choose')" @change="onPick" />
      </SettingRow>
      <p class="tp-sub note">{{ t('backups.what') }}</p>

      <section v-if="data.items.length">
        <h2>{{ t('backups.list') }}</h2>
        <ul>
          <li v-for="item in data.items" :key="item.name">
            <span class="words">
              <b>{{ dateTimeText(item.at) }}</b>
              <span class="tp-sub">{{ t(`backups.kind.${item.kind}`) }} · {{ formatBytes(item.size) }}</span>
            </span>
            <ActionMenu :actions="menu(item)" :label="t('backups.moreFor', { date: dateTimeText(item.at) })" />
          </li>
        </ul>
        <p class="tp-sub note">{{ t('backups.folder', { folder: data.folder }) }}</p>
      </section>
    </template>
  </AsyncState>
  <DownloadSheet v-model="downloading" />
  <RestoreSheet v-model="restoring" />
  <CommandSheet v-if="data" v-model="byCommand" :folder="data.folder" :lines="data.restore_by_command" />
</template>

<style scoped>
section {
  margin-top: 26px;
}

h2 {
  font-size: 14px;
  font-weight: 600;
}

li {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 54px;
  border-bottom: 1px solid var(--tp-border);
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

.note {
  margin-top: 12px;
  overflow-wrap: anywhere;
}
</style>
