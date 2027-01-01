<script setup lang="ts">
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { saveFile } from '@/shared/lib/download'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSyncApi } from '../api'

/** The recovery code, on the only occasion it can be seen. It cannot be closed by accident. */
const code = defineModel<string | null>('code', { required: true })
const api = useSyncApi()
const session = useSession()
const busy = ref(false)

const open = computed({ get: () => code.value !== null, set: (is) => is || (code.value = null) })
const text = computed(() => [t('sync.recovery.fileTitle'), session.user?.email ?? '', '', code.value ?? '', '', t('sync.recovery.why'), ''].join('\n'))

async function copy() {
  if (await copyText(code.value ?? '')) toastDone(t('ui.copied', { name: t('sync.recovery.name') }))
  else toastError(t('ui.copyBlocked'))
}
async function done() {
  busy.value = true
  if (await attempt(api.recoverySaved(), t('common.failed'))) code.value = null
  busy.value = false
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('sync.recovery.title')" :description="t('sync.recovery.why')" locked :width="520">
    <p class="code" data-testid="recovery-code">
      <span v-for="(part, n) in (code ?? '').split('-')" :key="n">{{ part }}</span>
    </p>
    <div class="tp-row">
      <UiButton icon="copy" @click="copy">{{ t('common.copy') }}</UiButton>
      <UiButton icon="down2" @click="saveFile('thingprism-sync-recovery-code.txt', text, 'text/plain;charset=utf-8')">{{ t('sync.recovery.save') }}</UiButton>
    </div>
    <p class="tp-sub lost">{{ t('sync.recovery.lost') }}</p>
    <template #footer>
      <UiButton kind="primary" wide :loading="busy" @click="done">{{ t('sync.recovery.done') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.code {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px 14px;
  margin: 16px 0 14px;
  padding: 18px 20px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font-family: var(--tp-mono);
  font-size: 17px;
  letter-spacing: 0.06em;
  text-align: center;
  user-select: all;
}

.lost {
  margin-top: 14px;
  line-height: 1.6;
}
</style>
