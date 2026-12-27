<script setup lang="ts">
import { computed, ref } from 'vue'

import { COPYRIGHT, LINKS } from '@/app/about'
import { useUpdates } from '@/app/updates/useUpdates'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import FeedbackSheet from '../components/FeedbackSheet.vue'
import UpdatePanel from '../components/UpdatePanel.vue'

/** 关于: the version and its updates, where the source is, where to report, and the licence. */
const updates = useUpdates()
const reporting = ref(false)

const automatic = computed({
  get: () => updates.status.value?.interval !== 'off',
  set: (on) => {
    const body = updates.settingsWith({ interval: on ? 'daily' : 'off' })
    if (body) void attempt(updates.save.mutateAsync(body), t('common.failed'))
  },
})
</script>

<template>
  <UpdatePanel />
  <SettingRow v-if="updates.status.value?.enabled" icon="refresh" :title="t('about.automatic')" :description="t('about.automaticHint')">
    <UiSwitch v-model="automatic" :label="t('about.automatic')" />
  </SettingRow>
  <SettingRow icon="github" title="GitHub" :description="t('about.source')">
    <UiButton icon="open" @click="openExternal(LINKS.repository)">{{ t('about.open') }}</UiButton>
  </SettingRow>
  <SettingRow icon="chat" :title="t('about.feedback')" :description="t('about.feedbackHint')">
    <UiButton @click="reporting = true">{{ t('about.report') }}</UiButton>
  </SettingRow>
  <SettingRow icon="cards" :title="t('about.licence')" :description="t('about.licenceHint')">
    <UiButton @click="openExternal(LINKS.license)">{{ t('about.view') }}</UiButton>
    <UiButton @click="openExternal(LINKS.notices)">{{ t('about.others') }}</UiButton>
  </SettingRow>
  <p class="tp-sub copyright">{{ COPYRIGHT }}</p>
  <FeedbackSheet v-model:open="reporting" />
</template>

<style scoped>
.copyright {
  margin-top: 18px;
}
</style>
