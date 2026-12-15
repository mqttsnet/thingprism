<script setup lang="ts">
import { IonItem, IonList, IonListHeader, IonToggle } from '@ionic/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { savePreferences, savePushPreferences, usePreferences, type Category } from '@/features/notifications/api'
import { categoryText } from '@/features/notifications/texts'

import { failed } from '../lib/feedback'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** 通知: which kinds of news show up as a notification here and which also come by email. */
const i18n = useI18n()
const { t } = i18n
const current = useCurrentWorkspace()
const client = useQueryClient()
const prefs = usePreferences(() => current.id)
const saving = ref<string | null>(null)

async function toggle(key: Category, channel: 'push' | 'email', enabled: boolean) {
  const now = prefs.data.value
  if (!now) return
  const muted = now.categories
    .filter((c) => c.channels.includes(channel))
    .filter((c) => (c.key === key ? !enabled : !c[channel]))
    .map((c) => c.key)
  saving.value = `${key}:${channel}`
  try {
    const saved = channel === 'push' ? await savePushPreferences(current.id, muted) : await savePreferences(current.id, muted)
    client.setQueryData(['notification-preferences', current.id], saved)
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    saving.value = null
  }
}
</script>

<template>
  <Page :title="t('notify.title')" back="/me" :back-text="t('tabs.me')">
    <p class="intro muted">{{ prefs.data.value?.mail_enabled ? t('notify.intro', { email: prefs.data.value.email }) : t('notify.noMail') }}</p>
    <template v-for="c in prefs.data.value?.categories ?? []" :key="c.key">
      <IonListHeader class="group-title">{{ categoryText(i18n, c).label }}</IonListHeader>
      <IonList inset class="list-inset">
        <IonItem v-if="c.channels.includes('push')">
          <IonToggle :checked="c.push" :disabled="saving !== null" justify="space-between" @ion-change="toggle(c.key, 'push', $event.detail.checked)">
            {{ t('notify.push') }}
          </IonToggle>
        </IonItem>
        <IonItem v-if="c.channels.includes('email') && prefs.data.value?.mail_enabled">
          <IonToggle :checked="c.email" :disabled="saving !== null" justify="space-between" @ion-change="toggle(c.key, 'email', $event.detail.checked)">
            {{ t('notify.email') }}
          </IonToggle>
        </IonItem>
      </IonList>
      <p v-if="categoryText(i18n, c).description" class="group-footer">{{ categoryText(i18n, c).description }}</p>
    </template>
  </Page>
</template>

<style scoped>
.intro {
  margin: 16px 20px 20px;
  font-size: 15px;
  line-height: 1.5;
}
</style>
