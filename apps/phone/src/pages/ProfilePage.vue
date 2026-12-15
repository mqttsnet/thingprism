<script setup lang="ts">
import { IonButton, IonInput, IonItem, IonLabel, IonList, IonNote } from '@ionic/vue'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useSession } from '@/app/auth/session'

import { failed, toast } from '../lib/feedback'
import Page from '../ui/Page.vue'

/** 个人资料: the name others see; the sign-in address is changed by a platform admin. */
const { t } = useI18n()
const session = useSession()
const name = ref(session.user?.display_name ?? '')
const saving = ref(false)

async function save() {
  saving.value = true
  try {
    await session.rename(name.value.trim())
    await toast(t('common.saved'), 'success')
  } catch (error) {
    await failed(error, t('common.failed'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Page :title="t('profile.title')" back="/me" :back-text="t('tabs.me')">
    <IonList inset class="list-inset first">
      <IonItem>
        <IonInput v-model="name" :label="t('profile.name')" label-placement="stacked" :maxlength="80" />
      </IonItem>
      <IonItem>
        <IonLabel>{{ t('profile.email') }}</IonLabel>
        <IonNote slot="end">{{ session.user?.email }}</IonNote>
      </IonItem>
    </IonList>
    <div class="primary-action">
      <IonButton expand="block" :disabled="saving || !name.trim() || name.trim() === session.user?.display_name" @click="save">
        {{ t('common.save') }}
      </IonButton>
    </div>
  </Page>
</template>

<style scoped>
.first {
  margin-top: 16px;
}
</style>
