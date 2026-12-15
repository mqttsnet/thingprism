<script setup lang="ts">
import { IonBadge, IonLabel, IonPage, IonRouterOutlet, IonTabBar, IonTabButton, IonTabs } from '@ionic/vue'
import { IconBooks, IconLayoutDashboard, IconSend, IconUser, IconUserCircle } from '@tabler/icons-vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { usePulse } from '../lib/pulse'
import { useCurrentWorkspace } from '../workspace'

/**
 * The tab bar: 工作台, 作品, 发布, 账号, 我的. A tab whose area the workspace has not been given is
 * left out. Each tab keeps its own stack of pages.
 */
const { t } = useI18n()
const current = useCurrentWorkspace()
const pulse = usePulse()
const unread = computed(() => pulse.data.value?.unread ?? 0)
</script>

<template>
  <IonPage>
    <IonTabs>
      <IonRouterOutlet />
      <IonTabBar slot="bottom" :translucent="true">
        <IonTabButton tab="home" href="/home" data-testid="tab-home">
          <IconLayoutDashboard :size="26" stroke="1.6" />
          <IonLabel>{{ t('tabs.home') }}</IonLabel>
          <IonBadge v-if="unread" color="danger">{{ unread > 99 ? '99+' : unread }}</IonBadge>
        </IonTabButton>
        <IonTabButton v-if="current.has('content')" tab="works" href="/works" data-testid="tab-works">
          <IconBooks :size="26" stroke="1.6" />
          <IonLabel>{{ t('tabs.works') }}</IonLabel>
        </IonTabButton>
        <IonTabButton v-if="current.has('publishing')" tab="jobs" href="/jobs" data-testid="tab-jobs">
          <IconSend :size="26" stroke="1.6" />
          <IonLabel>{{ t('tabs.jobs') }}</IonLabel>
        </IonTabButton>
        <IonTabButton v-if="current.has('accounts')" tab="accounts" href="/accounts" data-testid="tab-accounts">
          <IconUserCircle :size="26" stroke="1.6" />
          <IonLabel>{{ t('tabs.accounts') }}</IonLabel>
        </IonTabButton>
        <IonTabButton tab="me" href="/me" data-testid="tab-me">
          <IconUser :size="26" stroke="1.6" />
          <IonLabel>{{ t('tabs.me') }}</IonLabel>
        </IonTabButton>
      </IonTabBar>
    </IonTabs>
  </IonPage>
</template>

<style scoped>
ion-tab-button svg {
  margin-top: 2px;
}

ion-tab-button ion-badge {
  top: 2px;
  left: calc(50% + 8px);
}
</style>
