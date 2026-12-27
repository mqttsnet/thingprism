<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { leftText } from '@/features/accounts/quota'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { readyDevices } from '@/features/devices/rights'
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
import { createBody, fieldsFor, openModes, problemOf, updateBody, type WindowFields } from '../windowFields'
import { useWindowForm } from '../windowForm'
import FolderField from './FolderField.vue'
import MoreFields from './MoreFields.vue'
import SpaceField from './SpaceField.vue'

/** A new window, or the settings of one. Mounted once in the frame (../shell.ts). */
const form = useWindowForm()
const api = useInstanceApi()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const devices = useDevices()
const { providers, providerById, providerName } = useVendors()

const open = computed({ get: () => form.request !== null, set: (is) => is || form.close() })
const editing = ref<Instance | null>(null)
const fields = ref<WindowFields>(fieldsFor({ kind: 'new' }))
const tried = ref(false)
const busy = ref(false)

const tools = computed(() => usableTools(providers.value, pools.data.value ?? [], accounts.data.value ?? [], fields.value.provider))
const provider = computed(() => providerById.value.get(fields.value.provider))
const modes = computed(() => openModes(provider.value))
const unproven = computed(() => provider.value?.unproven?.[fields.value.openMode])
const others = computed(() => (windows.data.value ?? []).filter((w) => w.provider === fields.value.provider && w.id !== editing.value?.id))
const bindings = computed(() =>
  bindingChoices(fields.value.provider, pools.data.value ?? [], accounts.data.value ?? []).map((choice) => ({
    value: bindingKey(choice),
    label: choice.kind === 'pool' ? t('windows.poolNamed', { name: choice.pool.name }) : `${choice.account.name} · ${leftText({ quota: choice.login.quota })}`,
  })),
)
const computers = computed(() => readyDevices(devices.data.value ?? [], 'run'))
const computer = computed(() => computers.value.find((d) => d.id === fields.value.deviceId) ?? computers.value[0])
const problem = computed(() => (tried.value ? problemOf(fields.value) : null))
const mode = computed({ get: () => fields.value.openMode, set: (value) => value && (fields.value.openMode = value) })

watch(
  () => form.request,
  (request) => {
    if (!request) return
    editing.value = request.kind === 'edit' ? request.instance : null
    fields.value = fieldsFor(request)
    tried.value = false
    fields.value.provider ||= tools.value[0]?.id ?? ''
  },
)
// Another tool has other accounts and other ways to open it.
watch([() => fields.value.provider, bindings, modes], () => {
  if (!open.value) return
  if (!bindings.value.some((b) => b.value === fields.value.binding)) fields.value.binding = bindings.value[0]?.value ?? ''
  if (!modes.value.some((m) => m.mode === fields.value.openMode && m.usable)) fields.value.openMode = modes.value[0]?.mode ?? 'cli'
})

async function save() {
  tried.value = true
  if (problemOf(fields.value)) return
  busy.value = true
  const window = editing.value
  const work = window ? api.update(window.id, updateBody(fields.value, window)) : api.create(createBody(fields.value, t('windows.newName')))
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
      :options="tools.map((p) => ({ value: p.id, label: p.name, icon: p.icon }))"
      :label="t('windows.tool')"
      compact
      class="tools"
    />
    <TextField v-model="fields.name" :label="t('common.name')" :placeholder="t('windows.nameExample')" />
    <FolderField v-model="fields.workingDir" :pickable="computer?.is_this ?? false" :error="problem === 'folder' ? t('windows.folderMissing') : null" />
    <SelectField v-model="fields.binding" :label="t('windows.which')" :options="bindings" :empty="t('windows.noAccount')" />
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
        :options="modes.map((m) => ({ value: m.mode, label: t(`windows.mode.${m.mode}`), disabled: !m.usable }))"
      />
    </SettingRow>
    <p v-if="unproven" class="tp-sub tp-warn">{{ reasonText(unproven) }}</p>
    <MoreFields :key="editing?.id ?? fields.provider" v-model="fields" :editing="!!editing" :computers="computers" :computer="computer" />

    <template #footer>
      <p v-if="problem === 'binding'" class="tp-sub tp-warn problem">{{ t('windows.noAccount') }}</p>
      <UiButton kind="primary" wide :loading="busy" @click="save">{{ t(editing ? 'common.save' : 'windows.createAction') }}</UiButton>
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
