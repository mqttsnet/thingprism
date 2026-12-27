<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { useAccountApi } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useComputers } from '@/features/devices/useComputers'
import { attempt } from '@/shared/api/attempt'
import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { confirm } from '@/shared/ui/dialogs'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useCustomToolApi, useCustomTools } from '../api'
import { useCustomToolFlow } from '../flow'
import { fieldsOf, formFor, programOf, wrongIn } from '../form'

/**
 * 自定义工具: a name and a command. The computer looks for the program before anything is saved, and a
 * new tool gets its first account at once, so it can be started.
 */
const flow = useCustomToolFlow()
const signIn = useSignInFlow()
const api = useCustomToolApi()
const accounts = useAccountApi()

const form = ref(formFor())
const chosen = ref('')
const tried = ref(false)
const busy = ref(false)
const refused = ref('')

const open = computed({ get: () => flow.request !== null, set: (is) => is || flow.close() })
const editing = computed(() => (flow.request?.kind === 'edit' ? flow.request : null))
/** A program that will run there: only for computers of one's own. */
const { ready } = useComputers('manage')
const computers = computed(() => ready.value.filter((d) => d.mine))
const deviceId = computed(() => editing.value?.deviceId ?? (chosen.value || computers.value[0]?.id))

const tools = useCustomTools(() => editing.value?.deviceId)
const tool = computed(() => editing.value && tools.data.value?.find((x) => x.provider === editing.value?.provider))

watch(
  () => flow.request,
  (request) => {
    if (!request) return
    chosen.value = request.deviceId ?? ''
    tried.value = false
    refused.value = ''
    form.value = formFor(tool.value ?? undefined)
  },
)
watch(tool, (now) => now && (form.value = formFor(now)))
watch(form, () => (refused.value = ''), { deep: true })

const wrong = computed(() => (tried.value ? wrongIn(form.value) : null))
const errorOf = (field: 'name' | 'command' | 'variable') => (wrong.value === field ? t(`customTool.wrong.${field}`) : null)

async function attemptHere(work: () => Promise<void>) {
  busy.value = true
  refused.value = ''
  try {
    await work()
    flow.close()
  } catch (error) {
    refused.value =
      error instanceof ApiError && error.code === 'tool_not_found' ? t('customTool.notFound', { command: programOf(form.value.command) }) : errorText(error, t('common.failed'))
  } finally {
    busy.value = false
  }
}

function save() {
  tried.value = true
  const at = deviceId.value
  if (wrongIn(form.value) || !at) return
  void attemptHere(async () => {
    const saved = await api.save(at, fieldsOf(form.value), tool.value?.id)
    if (!editing.value) {
      // With a folder of its own the person signs in inside the tool; without, it is the sign-in that is there.
      // When that is refused the tool is there all the same, and 添加账号 has it.
      const first = { provider: saved.provider, method: saved.home_variable ? ('app' as const) : ('existing' as const), name: saved.name, device_id: at }
      const made = await attempt(accounts.startSignIn(first), t('common.failed'))
      accounts.changed()
      if (!made) return
      signIn.close()
    }
    toastDone(t(editing.value ? 'customTool.saved' : 'customTool.added', { name: saved.name }))
  })
}

async function remove() {
  const gone = tool.value
  if (!gone || !(await confirm({ title: t('customTool.removeTitle', { name: gone.name }), description: t('customTool.removeHint'), action: t('common.remove') }))) return
  void attemptHere(async () => {
    await api.remove(gone)
    toastDone(t('customTool.removed', { name: gone.name }))
  })
}
</script>

<template>
  <Sheet v-model:open="open" :title="t(editing ? 'customTool.settings' : 'customTool.title')" :description="t('customTool.hint')" :width="480">
    <form id="tp-custom-tool" @submit.prevent="save">
      <TextField v-model="form.name" :label="t('customTool.name')" :placeholder="t('customTool.nameExample')" :error="errorOf('name')" autofocus />
      <TextField v-model="form.command" :label="t('customTool.command')" :placeholder="t('customTool.commandExample')" :error="errorOf('command')" autocomplete="off" mono />
      <TextField
        v-model="form.variable"
        :label="t('customTool.variable')"
        :placeholder="t('customTool.variableExample')"
        :hint="t('customTool.variableHint')"
        :error="errorOf('variable')"
        autocomplete="off"
        mono
      />
      <SelectField
        v-if="!editing && computers.length > 1"
        :model-value="deviceId ?? ''"
        :label="t('customTool.computer')"
        :options="computers.map((d) => ({ value: d.id, label: d.name }))"
        @update:model-value="(id) => (chosen = id)"
      />
    </form>
    <AuthNote v-if="refused">{{ refused }}</AuthNote>
    <p v-if="editing && tool"><UiButton kind="link" icon="trash" @click="remove">{{ t('customTool.remove') }}</UiButton></p>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-custom-tool" :loading="busy" :disabled="!deviceId">{{ t(editing ? 'customTool.save' : 'customTool.add') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
p {
  margin-top: 12px;
}
</style>
