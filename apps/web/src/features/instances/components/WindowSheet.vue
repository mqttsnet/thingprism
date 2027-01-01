<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useAccounts } from '@/features/accounts/api'
import { leftText } from '@/features/accounts/quota'
import { modeText, useVendors } from '@/features/accounts/vendors'
import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useInstanceApi, useInstances, type Instance } from '../api'
import { bindingChoices, bindingKey, usableTools } from '../bindings'
import { createBody, fieldsFor, openModes, problemOf, updateBody, usualTerminal, type WindowFields } from '../windowFields'
import { useWindowForm } from '../windowForm'
import { useFolderAccount } from '../useFolderAccount'
import FolderField from './FolderField.vue'
import FolderMemory from './FolderMemory.vue'
import MoreFields from './MoreFields.vue'
import SpaceField from './SpaceField.vue'

/** A new window, or the settings of one. Mounted once in the frame (../shell.ts). */
const form = useWindowForm()
const preferences = usePreferences()
const api = useInstanceApi()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const connect = useConnectFlow()
const { ready: computers, lacks } = useComputers('run')
const { providers, providerById, providerName, providerIcon } = useVendors()

const open = computed({ get: () => form.request !== null, set: (is) => is || form.close() })
const editing = ref<Instance | null>(null)
const fields = ref<WindowFields>(fieldsFor({ kind: 'new' }))
const tried = ref(false)
const busy = ref(false)

const tools = computed(() => usableTools(providers.value, pools.data.value ?? [], accounts.data.value ?? [], fields.value.provider))
const provider = computed(() => providerById.value.get(fields.value.provider))
const unproven = computed(() => provider.value?.unproven?.[fields.value.openMode])
const others = computed(() => (windows.data.value ?? []).filter((w) => w.provider === fields.value.provider && w.id !== editing.value?.id))
const bindings = computed(() =>
  bindingChoices(fields.value.provider, pools.data.value ?? [], accounts.data.value ?? []).map((choice) => ({
    value: bindingKey(choice),
    label: choice.kind === 'pool' ? t('windows.poolNamed', { name: choice.pool.name }) : `${choice.account.name} · ${leftText({ quota: choice.login.quota })}`,
  })),
)
const computer = computed(() => computers.value.find((d) => d.id === fields.value.deviceId) ?? computers.value[0])
const modes = computed(() => openModes(provider.value, computer.value))
const problem = computed(() => (tried.value ? problemOf(fields.value) : null))
const mode = computed({ get: () => fields.value.openMode, set: (value) => value && (fields.value.openMode = value) })

watch(
  () => form.request,
  (request) => {
    if (!request) return
    editing.value = request.kind === 'edit' ? request.instance : null
    fields.value = fieldsFor(request)
    if (request.kind === 'new') fields.value.terminal = usualTerminal(computer.value, preferences.terminal)
    tried.value = false
    fields.value.provider ||= tools.value[0]?.id ?? ''
  },
)

/** The folder of a new window may have an account of its own. */
const memory = useFolderAccount(
  computed(() => {
    const { workingDir, temporary, provider: tool } = fields.value
    const deviceId = computer.value?.id
    return open.value && !editing.value && !temporary && workingDir.trim() && tool && deviceId ? { deviceId, path: workingDir.trim(), provider: tool } : null
  }),
)
const usual = computed(() => bindings.value.find((b) => b.value === memory.remembered.value))
watch(usual, (known) => {
  if (!known) return
  fields.value.binding = known.value
  // Another account this once does not change what the folder is used to.
  fields.value.remember = false
})
async function forget() {
  await attempt(memory.forget(), t('common.failed'))
  fields.value.remember = false
}

// Another tool has other accounts and other ways to open it.
watch([() => fields.value.provider, bindings, modes], ([tool], [before]) => {
  if (!open.value) return
  if (tool !== before && !editing.value) fields.value.openMode = modes.value[0]?.mode ?? 'cli'
  if (!bindings.value.some((b) => b.value === fields.value.binding)) fields.value.binding = bindings.value[0]?.value ?? ''
  if (!modes.value.some((m) => m.mode === fields.value.openMode && m.usable)) fields.value.openMode = modes.value[0]?.mode ?? 'cli'
})

async function save() {
  tried.value = true
  if (problemOf(fields.value)) return
  busy.value = true
  const window = editing.value
  const fallback = t(fields.value.temporary ? 'windows.temporary.name' : 'windows.newName')
  const work = window ? api.update(window.id, updateBody(fields.value, window)) : api.create(createBody(fields.value, fallback))
  const saved = await attempt(work, t('common.failed'))
  busy.value = false
  if (!saved) return
  open.value = false
  toastDone(window ? t('common.saved') : t('windows.starting', { name: saved.value.name }))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t(editing ? 'windows.settings' : 'windows.create')" :description="t('windows.createHint')">
    <PillFilter
      v-if="!editing"
      v-model="fields.provider"
      :options="tools.map((p) => ({ value: p.id, label: p.name, icon: providerIcon(p.id) }))"
      :label="t('windows.tool')"
      compact
      class="tools"
    />
    <TextField v-model="fields.name" :label="t('common.name')" :placeholder="t('windows.nameExample')" />
    <FolderField
      v-if="!(editing && fields.temporary)"
      v-model="fields.workingDir"
      v-model:temporary="fields.temporary"
      :can-be-temporary="!editing"
      :pickable="computer?.is_this ?? false" :error="problem === 'folder' ? t('windows.folderMissing') : null"
    />
    <SelectField v-model="fields.binding" :label="t('windows.which')" :options="bindings" :empty="t('windows.noAccount')" />
    <FolderMemory
      v-if="!editing && !fields.temporary && fields.workingDir.trim() && fields.binding"
      v-model="fields.remember"
      :usual="usual?.label ?? ''"
      :same="usual?.value === fields.binding"
      @forget="forget"
      @back="fields.binding = usual!.value"
    />
    <SpaceField
      v-if="!editing"
      v-model:space="fields.space"
      v-model:copy-from="fields.copyFrom"
      :tool="providerName(fields.provider)"
      :windows="others"
      :can-copy="provider?.supports.includes('copy_space') ?? false"
    />
    <SettingRow v-if="modes.length > 1" :title="t('windows.openWith')" dense class="mode">
      <Segmented
        v-model="mode"
        :label="t('windows.openWith')"
        :options="modes.map((m) => ({ value: m.mode, label: modeText(provider, m.mode), disabled: !m.usable }))"
      />
    </SettingRow>
    <p v-if="unproven" class="tp-sub tp-warn">{{ reasonText(unproven) }}</p>
    <MoreFields :key="editing?.id ?? fields.provider" v-model="fields" :editing="!!editing" :computers="computers" :computer="computer" />

    <template #footer>
      <p v-if="problem === 'binding'" class="tp-sub tp-warn problem">{{ t('windows.noAccount') }}</p>
      <p v-if="!editing && lacks === 'computer'" class="tp-sub tp-warn problem">{{ t('devices.connect.first') }}</p>
      <UiButton v-if="!editing && lacks === 'computer'" kind="primary" wide icon="pc" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
      <UiButton v-else kind="primary" wide :loading="busy" @click="save">{{ t(editing ? 'common.save' : 'windows.createAction') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.tools {
  margin-top: 16px;
}

.mode {
  margin-top: 10px;
}

.problem {
  margin-bottom: 8px;
}
</style>
