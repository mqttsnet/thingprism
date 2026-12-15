<script setup lang="ts">
import { IonButton, IonItem, IonLabel, IonList, useIonRouter } from '@ionic/vue'
import { IconBellOff } from '@tabler/icons-vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { phonePath } from '@/app/phoneApp'
import { fetchNotifications, markNotificationsRead, type NotificationItem } from '@/features/notifications/api'

import { failed } from '../lib/feedback'
import { useTime } from '../lib/time'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** 通知: the member's notifications, newest first. Opening one marks it read and follows its link. */
const { t } = useI18n()
const time = useTime()
const current = useCurrentWorkspace()
const client = useQueryClient()
const ionRouter = useIonRouter()

const inbox = useQuery({
  queryKey: computed(() => ['phone-inbox', current.id]),
  queryFn: () => fetchNotifications(current.id, { limit: 50 }),
  enabled: computed(() => !!current.id),
  refetchInterval: 30_000,
})
const items = computed(() => inbox.data.value?.items ?? [])

function refresh() {
  return Promise.all([
    client.invalidateQueries({ queryKey: ['phone-inbox'] }),
    client.invalidateQueries({ queryKey: ['phone-pulse'] }),
  ])
}

async function open(item: NotificationItem) {
  try {
    if (!item.read) await markNotificationsRead(current.id, { ids: [item.id], all: false })
  } catch (error) {
    await failed(error, t('common.failed'))
  }
  void refresh()
  const target = item.link ? phonePath(item.link) : null
  if (target) ionRouter.push(target)
}

async function readAll() {
  try {
    await markNotificationsRead(current.id, { all: true })
  } catch (error) {
    await failed(error, t('common.failed'))
  }
  await refresh()
}
</script>

<template>
  <Page :title="t('inbox.title')" back="/home" :back-text="t('tabs.home')" :refresh="refresh">
    <template #end>
      <IonButton v-if="items.some((i) => !i.read)" @click="readAll">{{ t('inbox.readAll') }}</IonButton>
    </template>
    <div v-if="inbox.isSuccess.value && !items.length" class="empty">
      <IconBellOff :size="44" stroke="1.4" />
      <p>{{ t('inbox.empty') }}</p>
    </div>
    <IonList v-else inset class="list-inset top" data-testid="phone-inbox">
      <IonItem v-for="item in items" :key="item.id" button :detail="!!item.link" @click="open(item)">
        <span slot="start" class="dot" :class="{ unread: !item.read, [item.level]: true }" />
        <IonLabel class="ion-text-wrap">
          <strong v-if="!item.read">{{ item.title }}</strong>
          <template v-else>{{ item.title }}</template>
          <span v-if="item.detail" class="detail-line">{{ item.detail }}</span>
          <span class="detail-line">{{ time.ago(item.created_at) }}</span>
        </IonLabel>
      </IonItem>
    </IonList>
  </Page>
</template>

<style scoped>
.top {
  margin-top: 16px;
}

.dot {
  width: 9px;
  height: 9px;
  margin-inline-end: 4px;
  border-radius: 50%;
  background: transparent;
}

.dot.unread {
  background: var(--ion-color-primary);
}

.dot.unread.error {
  background: var(--ion-color-danger);
}

.dot.unread.warning {
  background: var(--ion-color-warning);
}
</style>
