<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { hostOf, looksLikeLink } from '../links'
import { useConnectedServers, type ServerLook } from '../servers'

/**
 * 连接到服务器, on the computer itself: paste the link, see whose server it is and what it will be able
 * to do here, and only then say yes.
 */
const props = defineProps<{ /** A link the system opened the app with. */ given?: string | null }>()
const open = defineModel<boolean>('open', { required: true })
const servers = useConnectedServers()

const MAY = ['windows', 'signIn', 'tools', 'history'] as const
const link = ref('')
const found = ref<ServerLook | null>(null)
const busy = ref(false)
const refused = ref('')
const ready = computed(() => looksLikeLink(link.value))

watch(
  open,
  (is) => {
    if (!is) return
    // Any page can make the system open such a link, so nothing is asked of its address by itself.
    link.value = props.given ?? ''
    found.value = null
    refused.value = ''
  },
  { immediate: true },
)
watch(link, () => (refused.value = ''))

async function next() {
  busy.value = true
  refused.value = ''
  try {
    if (!found.value) found.value = await servers.look(link.value.trim())
    else {
      await servers.join(link.value.trim())
      open.value = false
      toastDone(t('devices.join.done', { address: hostOf(found.value.address) }))
    }
  } catch (error) {
    refused.value = errorText(error, t('common.failed'))
    found.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t(found ? 'devices.join.question' : 'devices.join.title', { address: hostOf(found?.address ?? '') })"
    :description="found ? undefined : t('devices.join.hint')"
    :width="480"
  >
    <template v-if="found">
      <dl class="facts">
        <KeyValue :name="t('devices.join.address')">{{ found.address }}</KeyValue>
        <KeyValue :name="t('shell.workspace')">{{ found.workspace }}</KeyValue>
        <KeyValue :name="t('devices.join.person')">{{ found.person }}</KeyValue>
      </dl>
      <h3 class="tp-heading">{{ t('devices.join.may') }}</h3>
      <ul>
        <li v-for="what in MAY" :key="what"><Icon name="check" :size="16" />{{ t(`devices.join.can.${what}`) }}</li>
      </ul>
      <p class="tp-sub">{{ t('devices.join.stays') }}</p>
      <p v-if="!found.encrypted" class="tp-sub">{{ t('devices.join.notEncrypted') }}</p>
    </template>
    <form v-else id="tp-join" @submit.prevent="next">
      <TextField v-model="link" :label="t('devices.connect.link')" placeholder="https://…/connect#…" mono autofocus />
    </form>
    <AuthNote v-if="refused">{{ refused }}</AuthNote>
    <template #footer>
      <UiButton v-if="found" kind="primary" wide :loading="busy" @click="next">{{ t('devices.join.yes') }}</UiButton>
      <UiButton v-else kind="primary" wide type="submit" form="tp-join" :loading="busy" :disabled="!ready">{{ t('devices.join.look') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.facts {
  margin-top: 8px;
}

h3 {
  margin: 18px 0 6px;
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
</style>
