<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { usePermissionsCatalog, useTeamApi, type CustomRole, type MemberRole, type PermissionItem } from '../api'

/** Create or edit a custom workspace role by selecting granular permissions from the catalogue. */
const target = defineModel<CustomRole | 'new' | null>('target', { required: true })
const api = useTeamApi()
const catalog = usePermissionsCatalog()

const form = reactive({ name: '', description: '', permissions: [] as string[] })
const busy = ref(false)
const isNew = ref(true)
const open = computed({ get: () => target.value !== null, set: (is) => is || (target.value = null) })

// What only owners have stays with them; the server refuses it, too.
const assignable = computed(() => (catalog.data.value ?? []).filter((p) => p.roles.includes('admin')))

const grouped = computed(() => {
  const map = new Map<string, PermissionItem[]>()
  for (const item of assignable.value) {
    const domain = item.key.split('.')[0] ?? 'other'
    const list = map.get(domain) ?? []
    list.push(item)
    map.set(domain, list)
  }
  return [...map.entries()]
})

const ready = computed(() => !!form.name.trim() && form.permissions.length > 0)

watch(target, (next) => {
  if (!next) return
  isNew.value = next === 'new'
  if (next === 'new') {
    const defaults = assignable.value.filter((p) => p.roles.includes('member')).map((p) => p.key)
    Object.assign(form, { name: '', description: '', permissions: defaults })
  } else {
    Object.assign(form, { name: next.name, description: next.description, permissions: [...next.permissions] })
  }
})

function applyPreset(role: MemberRole) {
  form.permissions = assignable.value.filter((p) => p.roles.includes(role)).map((p) => p.key)
}

function togglePermission(key: string, on: boolean) {
  const idx = form.permissions.indexOf(key)
  if (on && idx < 0) form.permissions.push(key)
  else if (!on && idx >= 0) form.permissions.splice(idx, 1)
}

async function save() {
  const at = target.value
  if (!ready.value || !at) return
  busy.value = true
  const payload = {
    name: form.name.trim(),
    description: form.description.trim(),
    permissions: [...form.permissions],
  }
  const work = at === 'new' ? api.createCustomRole(payload) : api.updateCustomRole(at.id, payload)
  const saved = await attempt(work, t('common.failed'))
  busy.value = false
  if (!saved) return
  target.value = null
  toastDone(t('common.saved'))
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t(isNew ? 'team.customRole.add' : 'team.customRole.edit')"
    :description="t('team.customRole.hint')"
  >
    <form id="tp-role-form" @submit.prevent="save">
      <TextField v-model="form.name" :label="t('common.name')" :placeholder="t('team.customRole.nameExample')" maxlength="80" />
      <TextField
        v-model="form.description"
        :label="t('team.customRole.description')"
        :placeholder="t('team.customRole.descriptionPlaceholder')"
        maxlength="200"
      />
      <div class="presets">
        <span class="tp-sub">{{ t('team.customRole.copyPreset') }}</span>
        <div class="preset-buttons">
          <UiButton v-for="preset in (['admin', 'member', 'viewer'] as const)" :key="preset" type="button" @click="applyPreset(preset)">
            {{ t(`roles.${preset}`) }}
          </UiButton>
        </div>
      </div>

      <div class="groups">
        <div v-for="[domain, items] in grouped" :key="domain" class="domain">
          <p class="domain-title">{{ domain }}</p>
          <div v-for="item in items" :key="item.key" class="perm-row">
            <span class="perm-text">
              <span>{{ item.label }}</span>
              <code class="perm-key">{{ item.key }}</code>
            </span>
            <UiSwitch
              :model-value="form.permissions.includes(item.key)"
              :label="item.label"
              @update:model-value="(on) => togglePermission(item.key, on)"
            />
          </div>
        </div>
      </div>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-role-form" :loading="busy" :disabled="!ready">
        {{ t('common.save') }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.presets {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 12px;
}

.preset-buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.groups {
  display: grid;
  gap: 12px;
  margin-top: 14px;
}

.domain {
  display: grid;
  gap: 6px;
  padding-top: 10px;
  border-top: 1px solid var(--tp-border);
}

.domain-title {
  margin: 0;
  font-size: 0.78rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--tp-text-muted);
}

.perm-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 4px 0;
}

.perm-text {
  display: grid;
  gap: 2px;
  font-size: 0.88rem;
}

.perm-key {
  font-size: 0.75rem;
  color: var(--tp-text-muted);
}
</style>
