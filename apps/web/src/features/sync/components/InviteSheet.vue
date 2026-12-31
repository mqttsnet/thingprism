<script setup lang="ts">
import { onScopeDispose, ref, shallowRef, watch } from 'vue'

import OwnPassword from '@/features/account/components/OwnPassword.vue'
import { errorText } from '@/shared/api/client'
import type { Schemas } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { clockText } from '@/shared/lib/time'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Halo from '@/shared/ui/Halo.vue'
import Icon from '@/shared/ui/Icon.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSyncApi } from '../api'

/**
 * 添加电脑: a link that this computer makes itself. While it is shown, this computer looks whether somebody
 * has come, and lets them in; so it has to stay open until then.
 */
const LOOK_MS = 1_500
const open = defineModel<boolean>('open', { required: true })
const api = useSyncApi()

const password = ref('')
const wrong = ref<string | null>(null)
const busy = ref(false)
const made = shallowRef<Schemas['SyncInvitation'] | null>(null)
const joined = ref<string | null>(null)
const over = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined

function clear() {
  clearTimeout(timer)
  password.value = ''
  wrong.value = joined.value = made.value = null
  over.value = false
}
watch(open, clear)
watch(password, () => (wrong.value = null))
onScopeDispose(clear)

async function make() {
  busy.value = true
  over.value = false
  try {
    made.value = await api.invite(password.value)
    timer = setTimeout(() => void look(made.value!.id), LOOK_MS)
  } catch (error) {
    wrong.value = errorText(error, t('common.failed'))
    made.value = null
  } finally {
    busy.value = false
  }
}

async function look(id: string) {
  // One that fails is no reason to stop: the other computer may be waiting.
  const state = await api.invitation(id).catch(() => null)
  if (made.value?.id !== id) return
  if (state?.state === 'joined') joined.value = state.computer
  else if (state?.state === 'over') over.value = true
  else timer = setTimeout(() => void look(id), LOOK_MS)
}
</script>

<template>
  <Sheet v-model:open="open" :title="joined === null ? t('sync.invite.title') : undefined" :description="made ? undefined : t('sync.invite.hint')" :label="t('sync.invite.title')" :width="520">
    <Halo v-if="joined !== null" icon="pc" state="good" :title="t('sync.invite.joined', { name: joined })" :description="t('sync.invite.joinedHint')" />
    <Halo v-else-if="over" icon="clock" state="bad" :title="t('sync.invite.over')" />
    <template v-else-if="made">
      <p>{{ t('sync.invite.paste') }}</p>
      <CopyRow :name="t('sync.invite.link')" :value="made.link" data-testid="sync-link" />
      <p class="tp-sub waiting"><Icon name="refresh" :size="15" />{{ t('sync.invite.waiting', { time: clockText(made.expires_at) }) }}</p>
    </template>
    <form v-else id="tp-sync-invite" @submit.prevent="make">
      <OwnPassword v-model="password" :label="t('sync.invite.password')" :error="wrong" />
    </form>
    <template v-if="joined !== null || over || !made" #footer>
      <UiButton v-if="joined !== null" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
      <UiButton v-else-if="over" kind="primary" wide :loading="busy" @click="make">{{ t('sync.invite.again') }}</UiButton>
      <UiButton v-else kind="primary" wide type="submit" form="tp-sync-invite" :loading="busy" :disabled="!password">{{ t('sync.invite.make') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.waiting {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
}

.waiting :deep(.icon) {
  animation: tp-spin 1.4s linear infinite;
}
</style>
