<script setup lang="ts">
import {
  actionSheetController,
  IonBadge,
  IonButton,
  IonFooter,
  IonItem,
  IonLabel,
  IonList,
  IonListHeader,
  IonModal,
  IonNote,
  IonSpinner,
  IonToolbar,
  useIonRouter,
} from '@ionic/vue'
import { IconPencil } from '@tabler/icons-vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { getDraft } from '@/features/editor/api'
import { useWork } from '@/features/library/api'
import { assetUrl } from '@/features/media/api'
import { fetchJobs, STATUS_TONE } from '@/features/publishing/api'
import { platformById, usePlatforms } from '@/features/variants/api'
import type { DocNode } from '@/shared/lib/doc'
import DocView from '@/shared/ui/DocView'

import { useTime } from '../lib/time'
import { TONE_COLOR } from '../lib/tone'
import Page from '../ui/Page.vue'
import PublishSheet from '../ui/PublishSheet.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * One work: read it (the same document view as the web app), edit its title and text, see its
 * platform versions and where it was published, and publish it (one primary action).
 */
const { t } = useI18n()
const time = useTime()
const route = useRoute()
const ionRouter = useIonRouter()
const current = useCurrentWorkspace()
const client = useQueryClient()
const workId = computed(() => String(route.params.workId))
const work = useWork(() => current.id, workId)
const detail = computed(() => work.data.value)
const platforms = usePlatforms(() => current.id)

const master = useQuery({
  queryKey: computed(() => ['draft', current.id, detail.value?.master_document_id]),
  queryFn: () => getDraft(current.id, detail.value!.master_document_id),
  enabled: computed(() => !!detail.value),
})
const variants = computed(() => (detail.value?.documents ?? []).filter((d) => d.kind === 'variant'))
const jobs = useQuery({
  queryKey: computed(() => ['publish-jobs', current.id, 'work', workId.value]),
  queryFn: () => fetchJobs(current.id, { workId: workId.value, limit: 10 }),
  enabled: computed(() => current.has('publishing')),
})

const canPublish = computed(() => current.has('publishing') && current.can('operator'))
const publishing = ref(false)
const preselect = ref<string[]>([])

function platformName(id: string | null | undefined): string {
  return platformById(platforms.data.value, id)?.name ?? id ?? ''
}

function openPublish(variantIds: string[] = []) {
  preselect.value = variantIds
  publishing.value = true
}

async function variantActions(documentId: string) {
  const sheet = await actionSheetController.create({
    buttons: [
      ...(current.can('editor') ? [{ text: t('work.editText'), data: 'edit' }] : []),
      ...(canPublish.value ? [{ text: t('work.publishThis'), data: 'publish' }] : []),
      { text: t('common.cancel'), role: 'cancel' },
    ],
  })
  await sheet.present()
  const { data } = await sheet.onDidDismiss()
  if (data === 'edit') ionRouter.push(`/works/${workId.value}/edit?doc=${documentId}`)
  if (data === 'publish') openPublish([documentId])
}

function refresh() {
  return Promise.all([
    client.invalidateQueries({ queryKey: ['work'] }),
    client.invalidateQueries({ queryKey: ['draft'] }),
    client.invalidateQueries({ queryKey: ['publish-jobs'] }),
  ])
}

async function published() {
  publishing.value = false
  await refresh()
}
</script>

<template>
  <Page :title="detail?.title || t('work.title')" back="/works" :back-text="t('tabs.works')" :refresh="refresh">
    <template #end>
      <IonButton v-if="detail && current.can('editor')" :router-link="`/works/${workId}/edit`" :aria-label="t('work.edit')" data-testid="phone-work-edit">
        <IconPencil :size="24" stroke="1.8" />
      </IonButton>
    </template>

    <div v-if="!detail || !master.data.value" class="empty"><IonSpinner /></div>
    <template v-else>
      <article class="reading">
        <h1>{{ master.data.value.title || t('common.untitled') }}</h1>
        <p class="muted meta">
          {{ time.ago(detail.updated_at) }}<template v-if="detail.ai_generated"> · {{ t('work.ai') }}</template>
        </p>
        <DocView :doc="master.data.value.body as unknown as DocNode" title="" :asset-url="(id: string) => assetUrl(current.id, id)" />
      </article>

      <template v-if="variants.length">
        <IonListHeader class="group-title">{{ t('work.variants') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="doc in variants" :key="doc.id" button detail @click="variantActions(doc.id)">
            <IonLabel>
              {{ platformName(doc.platform) }}
              <span class="detail-line">{{ doc.title || t('common.untitled') }}</span>
            </IonLabel>
            <IonBadge v-if="doc.errors" slot="end" color="danger">{{ t('work.problems', { count: doc.errors }) }}</IonBadge>
            <IonBadge v-else-if="doc.warnings" slot="end" color="warning">{{ t('work.warnings', { count: doc.warnings }) }}</IonBadge>
          </IonItem>
        </IonList>
      </template>

      <template v-if="jobs.data.value?.items.length">
        <IonListHeader class="group-title">{{ t('work.jobs') }}</IonListHeader>
        <IonList inset class="list-inset">
          <IonItem v-for="job in jobs.data.value.items" :key="job.id" :router-link="`/jobs/${job.id}`" detail>
            <IonLabel>
              {{ platformName(job.platform) }} · {{ job.account_name }}
              <span class="detail-line">{{ time.ago(job.updated_at) }}</span>
            </IonLabel>
            <IonNote slot="end" :color="TONE_COLOR[STATUS_TONE[job.status]]">{{ job.status_label }}</IonNote>
          </IonItem>
        </IonList>
      </template>
    </template>

    <template #footer>
      <IonFooter v-if="detail && canPublish" :translucent="true">
        <IonToolbar>
          <div class="footer-action">
            <IonButton expand="block" data-testid="phone-publish-open" @click="openPublish()">{{ t('work.publish') }}</IonButton>
          </div>
        </IonToolbar>
      </IonFooter>
    </template>

    <IonModal :is-open="publishing" :can-dismiss="true" @did-dismiss="publishing = false">
      <PublishSheet v-if="detail" :work="detail" :preselect="preselect" @close="publishing = false" @published="published" @changed="refresh" />
    </IonModal>
  </Page>
</template>

<style scoped>
.reading {
  margin-bottom: 24px;
  padding: 8px 20px 24px;
  background: var(--tp-cell);
}

.reading h1 {
  margin: 8px 0 4px;
  font-size: 26px;
  font-weight: 700;
  line-height: 1.25;
}

.meta {
  margin: 0 0 16px;
  font-size: 13px;
}

.footer-action {
  padding: 6px 16px;
}

.footer-action ion-button {
  --border-radius: 12px;
  min-height: 48px;
  font-size: 17px;
  font-weight: 600;
}
</style>
