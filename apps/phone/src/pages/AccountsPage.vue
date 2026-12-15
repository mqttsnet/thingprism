<script setup lang="ts">
import { IonItem, IonLabel, IonList, IonListHeader, IonNote } from '@ionic/vue'
import { IconUserCircle } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { STATUS_TONE, useAccounts, type Account } from '@/features/accounts/api'
import { platformById, usePlatforms } from '@/features/variants/api'

import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** 账号: the platform accounts granted to you, by platform, with their login state. */
const { t } = useI18n()
const current = useCurrentWorkspace()
const client = useQueryClient()
const platforms = usePlatforms(() => current.id)
const accounts = useAccounts(() => current.id, { usable: true })

const groups = computed(() => {
  const byPlatform = new Map<string, Account[]>()
  for (const a of accounts.data.value ?? []) byPlatform.set(a.platform, [...(byPlatform.get(a.platform) ?? []), a])
  return [...byPlatform].map(([platform, list]) => ({ platform, name: platformById(platforms.data.value, platform)?.name ?? platform, list }))
})

function note(a: Account): string {
  if (a.lease) return t('accounts.busy')
  if (a.checking) return t('accounts.checking')
  if (a.paused) return t('accounts.paused')
  return a.status_label
}
</script>

<template>
  <Page :title="t('accounts.title')" large :refresh="() => client.invalidateQueries({ queryKey: ['accounts'] })">
    <div v-if="accounts.isSuccess.value && !groups.length" class="empty">
      <IconUserCircle :size="44" stroke="1.4" />
      <p>{{ t('accounts.empty') }}</p>
    </div>
    <template v-for="group in groups" :key="group.platform">
      <IonListHeader class="group-title">{{ group.name }}</IonListHeader>
      <IonList inset class="list-inset" :data-testid="`phone-accounts-${group.platform}`">
        <IonItem v-for="a in group.list" :key="a.id" :router-link="`/accounts/${a.id}`" detail>
          <IonLabel>
            {{ a.name }}
            <span v-if="a.status_reason && a.status !== 'active'" class="detail-line">{{ a.status_reason }}</span>
          </IonLabel>
          <IonNote slot="end" :color="a.paused ? 'medium' : TONE_COLOR[STATUS_TONE[a.status]]">{{ note(a) }}</IonNote>
        </IonItem>
      </IonList>
    </template>
    <p class="group-footer">{{ t('accounts.computer') }}</p>
  </Page>
</template>
