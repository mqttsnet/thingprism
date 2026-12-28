<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { ownComputers, readyDevices } from '@/features/devices/rights'
import { useInstanceApi } from '@/features/instances/api'
import { serverIsHere } from '@/features/transfer/state'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useMoveConversation } from '../useMoveConversation'
import { useTerminal } from '../useTerminal'

/** 换台电脑接着做: which computer, in which folder there, with which of its accounts. */
defineProps<{ workspaceId: string }>()
const flow = useMoveConversation()
const terminal = useTerminal()
const devices = useDevices()
const accounts = useAccounts()
const api = useInstanceApi()
const { providerName } = useVendors()

const open = computed({ get: () => flow.conversation !== null, set: (is) => is || moving.value || flow.close() })
const conversation = useLast(() => flow.conversation)
const form = reactive({ device: '', folder: '', account: '' })
const moving = ref(false)
/** The server hands on the key of the other computer: with one of somebody else's that is a matter of trust. */
const away = !serverIsHere(globalThis.location.hostname)
const error = ref<string | null>(null)

/** Accounts that are signed in with this tool, by the computer they are signed in on. */
const signedIn = computed(() =>
  (accounts.data.value ?? []).flatMap((a) =>
    a.logins.filter((l) => l.provider === conversation.value?.provider).map((l) => ({ device: a.device_id, value: l.account_id, label: a.name })),
  ),
)
/** One's own computers that are on and where the tool is signed in. */
const targets = computed(() =>
  readyDevices(ownComputers(devices.data.value ?? []), 'run').filter((d) => d.id !== conversation.value?.device_id && signedIn.value.some((a) => a.device === d.id)),
)
const choices = computed(() => signedIn.value.filter((a) => a.device === form.device))

watch(
  () => flow.conversation,
  (chosen) => {
    if (!chosen) return
    Object.assign(form, { device: targets.value[0]?.id ?? '', folder: '', account: '' })
    error.value = null
  },
)
watch(() => form.device, () => (form.account = ''))
watch(form, () => (error.value = null))

async function move() {
  const c = conversation.value
  if (!c) return
  if (!form.folder.trim()) {
    error.value = t('terminal.move.needFolder')
    return
  }
  moving.value = true
  try {
    const window = await api.move(c.id, { device_id: form.device, working_dir: form.folder.trim(), account_id: form.account || null })
    moving.value = false
    flow.close()
    const device = devices.byId.value.get(form.device)
    toastDone(t('terminal.move.done', { device: device?.name ?? '' }))
    // On this computer it opens in a terminal of its own; the one over there is seen from here.
    if (!device?.is_this) terminal.open(window)
  } catch (problem) {
    error.value = errorText(problem, t('common.failed'))
  } finally {
    moving.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('terminal.move.title')" :description="t('terminal.move.hint')" :locked="moving" :width="460">
    <p v-if="!targets.length" class="tp-sub none">{{ t('terminal.move.noTarget', { tool: providerName(conversation?.provider) }) }}</p>
    <form v-else id="move-conversation" @submit.prevent="move">
      <SelectField v-model="form.device" :label="t('terminal.move.device')" :options="targets.map((d) => ({ value: d.id, label: d.name }))" />
      <TextField v-model="form.folder" :label="t('terminal.move.folder')" :hint="t('terminal.move.folderHint')" :placeholder="t('terminal.move.folderExample')" :error="error" mono data-autofocus />
      <SelectField
        v-if="choices.length > 1"
        v-model="form.account"
        :label="t('terminal.move.account')"
        :options="[{ value: '', label: t('terminal.move.usual') }, ...choices]"
      />
    </form>
    <p v-if="targets.length && away" class="tp-sub tp-warn trust">{{ t('terminal.move.trust') }}</p>
    <template v-if="targets.length" #footer>
      <UiButton kind="primary" wide type="submit" form="move-conversation" :loading="moving" data-testid="move-conversation">{{ t(moving ? 'terminal.move.moving' : 'terminal.move.go') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.none,
.trust {
  margin-top: 14px;
}
</style>
