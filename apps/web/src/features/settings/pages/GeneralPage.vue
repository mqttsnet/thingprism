<script setup lang="ts">
import { computed } from 'vue'

import { useAppearance } from '@/app/appearance'
import { useLanguage } from '@/app/language'
import { generalSettings } from '@/app/shell'
import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { t, type Language } from '@/shared/i18n/text'
import { inDesktopApp } from '@/shared/native/desktop'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'

import DesktopSettings from '../components/DesktopSettings.vue'

/** How the app looks and speaks, and what features add (./shell.ts of each). */
const appearance = useAppearance()
const languages = useLanguage()
const { workspaceId } = useWorkspace()

const language = computed({
  get: () => languages.language,
  set: (next: Language) => void attempt(languages.choose(next), t('settings.notStored')),
})
</script>

<template>
  <div class="rows">
    <SettingRow icon="palette" :title="t('settings.appearance')">
      <Segmented
        :model-value="appearance.mode"
        :label="t('settings.appearance')"
        :options="[
          { value: 'light', label: t('settings.light'), icon: 'sun' },
          { value: 'dark', label: t('settings.dark'), icon: 'moon' },
          { value: 'auto', label: t('settings.system'), icon: 'auto' },
        ]"
        @update:model-value="(mode) => mode && appearance.set(mode)"
      />
    </SettingRow>
    <SettingRow icon="globe" :title="t('settings.language')">
      <Segmented
        v-model="language"
        :label="t('settings.language')"
        :options="[
          { value: 'auto', label: t('common.auto') },
          { value: 'zh-CN', label: t('settings.chinese') },
          { value: 'en', label: t('settings.english') },
        ]"
      />
    </SettingRow>
    <DesktopSettings v-if="inDesktopApp()" />
    <component :is="part.component" v-for="part in generalSettings" :key="part.id" :workspace-id="workspaceId" />
  </div>
</template>

<style scoped>
.rows {
  max-width: 640px;
}
</style>
