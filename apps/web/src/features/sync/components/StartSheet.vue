<script setup lang="ts">
import { ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { hostOf } from '@/features/devices/links'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSyncApi, type SyncLook } from '../api'

/**
 * Where a link leads, whose name it is kept in, and what that server can and cannot do. Any page can make
 * the system open such a link, so nothing begins before somebody has said yes here.
 */
const props = defineProps<{ link: string | null }>()
const emit = defineEmits<{ closed: []; started: [recoveryCode: string | null] }>()
const api = useSyncApi()

const FACTS = ['cannotRead', 'cannotAct', 'passwords'] as const
const open = ref(false)
const found = ref<SyncLook | null>(null)
const busy = ref(false)
const refused = ref('')

watch(
  () => props.link,
  async (link) => {
    open.value = !!link
    found.value = null
    refused.value = ''
    if (!link) return
    try {
      const seen = await api.look(link)
      if (props.link === link) found.value = seen
    } catch (error) {
      refused.value = errorText(error, t('common.failed'))
    }
  },
  { immediate: true },
)
watch(open, (is) => is || emit('closed'))

async function start() {
  if (!props.link) return
  busy.value = true
  refused.value = ''
  try {
    const code = await api.start(props.link)
    open.value = false
    emit('started', code)
  } catch (error) {
    refused.value = errorText(error, t('common.failed'))
    found.value = null // the link has been used, or never was any good
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="found ? t('sync.start.title', { address: hostOf(found.address) }) : t('sync.title')" :locked="busy" :width="520">
    <template v-if="found">
      <dl>
        <KeyValue :name="t('sync.start.server')">{{ found.address }}</KeyValue>
        <KeyValue :name="t('sync.start.person')">{{ found.person }}</KeyValue>
      </dl>
      <ul>
        <li v-for="fact in FACTS" :key="fact"><Icon name="check" :size="16" />{{ t(`sync.start.${fact}`) }}</li>
      </ul>
      <p v-if="!found.encrypted" class="tp-sub">{{ t('sync.start.notEncrypted') }}</p>
      <p v-if="busy && found.asks_computer" class="tp-sub" role="status">{{ t('sync.start.waits') }}</p>
    </template>
    <AuthNote v-else-if="refused">{{ refused }}</AuthNote>
    <Icon v-else name="refresh" class="loading" />
    <template v-if="found" #footer>
      <UiButton kind="primary" wide :loading="busy" @click="start">{{ t(found.holds ? 'sync.start.join' : 'sync.start.first') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
ul {
  margin-top: 14px;
}

li {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 30px;
}

p {
  margin-top: 10px;
  line-height: 1.55;
}

.loading {
  display: block;
  margin: 24px auto;
  animation: tp-spin 1.4s linear infinite;
}
</style>
