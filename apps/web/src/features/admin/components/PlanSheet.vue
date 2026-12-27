<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'

import { completeFeatures, FEATURES, type Feature } from '@/app/workspaceFeatures'
import { attempt } from '@/shared/api/attempt'
import { listText, t } from '@/shared/i18n/text'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { putWorkspaceDefaults, putWorkspacePlan, type AdminWorkspace, type WorkspacePlan } from '../api'

/** What one workspace may use, or what new ones start with. */
const props = defineProps<{ defaults: WorkspacePlan | undefined }>()
const target = defineModel<AdminWorkspace | 'defaults' | null>('target', { required: true })
const client = useQueryClient()

const plan = reactive({ features: [] as Feature[], members: '', accounts: '' })
const title = ref('')
const busy = ref(false)
const open = computed({ get: () => target.value !== null, set: (is) => is || (target.value = null) })

watch(target, (next) => {
  const from = next === 'defaults' ? props.defaults : next
  if (!from) return
  title.value = next === 'defaults' ? t('admin.workspace.defaults') : (next as AdminWorkspace).name
  Object.assign(plan, { features: [...from.features], members: from.max_members?.toString() ?? '', accounts: from.max_accounts?.toString() ?? '' })
})

/** Features that go off together with this one. */
const neededBy = (feature: Feature) => FEATURES.filter((f) => f.requires.includes(feature)).map((f) => t(f.label))
const hintOf = (feature: (typeof FEATURES)[number]) => {
  const with_ = neededBy(feature.key)
  return [t(feature.description), with_.length ? t('admin.workspace.offToo', { names: listText(with_) }) : ''].filter(Boolean).join(' ')
}
const limit = (text: string) => {
  const number = Number.parseInt(text, 10)
  return Number.isFinite(number) && number >= 0 ? number : null
}

async function save() {
  const at = target.value
  if (!at) return
  busy.value = true
  const body: WorkspacePlan = { features: plan.features, max_members: limit(plan.members), max_accounts: limit(plan.accounts) }
  const saved = await attempt<unknown>(at === 'defaults' ? putWorkspaceDefaults(body) : putWorkspacePlan(at.id, body), t('common.failed'))
  busy.value = false
  if (!saved) return
  target.value = null
  toastDone(t(at === 'defaults' ? 'admin.workspace.defaultsSaved' : 'admin.workspace.saved', { name: title.value }))
  for (const key of ['admin-workspaces', 'admin-workspace-defaults']) void client.invalidateQueries({ queryKey: [key] })
}
</script>

<template>
  <Sheet v-model:open="open" :title="title" :description="t(target === 'defaults' ? 'admin.workspace.defaultsHint' : 'admin.workspace.planHint')">
    <SettingRow v-for="feature in FEATURES" :key="feature.key" :title="t(feature.label)" :description="hintOf(feature)" dense>
      <UiSwitch
        :model-value="plan.features.includes(feature.key)"
        :label="t(feature.label)"
        @update:model-value="(on) => (plan.features = completeFeatures(plan.features, feature.key, on))"
      />
    </SettingRow>
    <div class="pair">
      <TextField v-model="plan.members" type="number" min="1" :label="t('admin.workspace.maxMembers')" :placeholder="t('admin.workspace.noLimit')" />
      <TextField v-model="plan.accounts" type="number" min="0" :label="t('admin.workspace.maxAccounts')" :placeholder="t('admin.workspace.noLimit')" />
    </div>
    <p class="tp-sub note">{{ t('admin.workspace.limitHint') }}</p>
    <template #footer><UiButton kind="primary" wide :loading="busy" @click="save">{{ t('common.save') }}</UiButton></template>
  </Sheet>
</template>

<style scoped>
.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.note {
  margin-top: 8px;
}
</style>
