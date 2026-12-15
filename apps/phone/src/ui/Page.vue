<script setup lang="ts">
import {
  IonBackButton,
  IonButtons,
  IonContent,
  IonHeader,
  IonPage,
  IonRefresher,
  IonRefresherContent,
  IonTitle,
  IonToolbar,
  type RefresherCustomEvent,
} from '@ionic/vue'
import { useI18n } from 'vue-i18n'

/**
 * Every screen of the phone app: an iOS navigation bar (back with the parent's name, the title,
 * buttons on the right) and the content on the grouped background. Tab pages have a large title
 * that collapses into the bar on scrolling; pull to refresh when `refresh` is given.
 */
const props = defineProps<{
  title: string
  /** A tab's top page: large title. */
  large?: boolean
  /** Where 返回 goes when there is no history (a page opened from a link). */
  back?: string
  backText?: string
  refresh?: () => Promise<unknown>
  /** White background instead of the grouped grey (reading a document). */
  plain?: boolean
}>()

const { t } = useI18n()

async function onRefresh(event: RefresherCustomEvent) {
  try {
    await props.refresh?.()
  } finally {
    await event.target.complete()
  }
}
</script>

<template>
  <IonPage>
    <IonHeader :translucent="true">
      <IonToolbar>
        <IonButtons slot="start">
          <IonBackButton v-if="back" :default-href="back" :text="backText ?? t('common.back')" />
          <slot name="start" />
        </IonButtons>
        <IonTitle>{{ title }}</IonTitle>
        <IonButtons slot="end">
          <slot name="end" />
        </IonButtons>
      </IonToolbar>
      <slot name="toolbar" />
    </IonHeader>
    <IonContent :fullscreen="true" :class="{ grouped: !plain }">
      <IonHeader v-if="large" collapse="condense">
        <IonToolbar>
          <IonTitle size="large">{{ title }}</IonTitle>
        </IonToolbar>
        <slot name="large" />
      </IonHeader>
      <IonRefresher v-if="refresh" slot="fixed" @ion-refresh="onRefresh">
        <IonRefresherContent />
      </IonRefresher>
      <slot />
    </IonContent>
    <slot name="footer" />
  </IonPage>
</template>
