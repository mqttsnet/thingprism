<script setup lang="ts">
import { IonButton, IonItem, IonLabel, IonList, IonSearchbar, IonToolbar, useIonRouter } from '@ionic/vue'
import { IconBooks, IconPlus } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { createWork, useWorks } from '@/features/library/api'

import { failed } from '../lib/feedback'
import { useTime } from '../lib/time'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/** 作品: search and open works; 新建 starts an empty work and opens it for writing. */
const { t } = useI18n()
const time = useTime()
const current = useCurrentWorkspace()
const client = useQueryClient()
const ionRouter = useIonRouter()
const q = ref('')
const works = useWorks(() => current.id, () => ({ q: q.value, limit: 100 }))
const creating = ref(false)

async function create() {
  creating.value = true
  try {
    const work = await createWork(current.id, '')
    await client.invalidateQueries({ queryKey: ['works'] })
    ionRouter.push(`/works/${work.id}/edit`)
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <Page :title="t('works.title')" large :refresh="() => client.invalidateQueries({ queryKey: ['works'] })">
    <template #end>
      <IonButton v-if="current.can('editor')" :disabled="creating" :aria-label="t('works.new')" data-testid="phone-work-new" @click="create">
        <IconPlus :size="26" stroke="1.8" />
      </IonButton>
    </template>
    <template #large>
      <IonToolbar>
        <IonSearchbar v-model="q" :debounce="300" :placeholder="t('works.search')" />
      </IonToolbar>
    </template>

    <div v-if="works.isSuccess.value && !works.data.value?.items.length" class="empty">
      <IconBooks :size="44" stroke="1.4" />
      <p>{{ q ? t('works.noMatch') : t('works.empty') }}</p>
    </div>
    <IonList v-else inset class="list-inset" data-testid="phone-works">
      <IonItem v-for="work in works.data.value?.items ?? []" :key="work.id" :router-link="`/works/${work.id}`" detail>
        <IonLabel>
          {{ work.title || t('common.untitled') }}
          <span v-if="work.summary" class="detail-line clamp">{{ work.summary }}</span>
          <span class="detail-line">{{ time.ago(work.updated_at) }}</span>
        </IonLabel>
      </IonItem>
    </IonList>
  </Page>
</template>

<style scoped>
.clamp {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
</style>
