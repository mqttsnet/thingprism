<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import Avatar from '@/shared/ui/Avatar.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTeamApi, useTeamMembers, type TeamGroup } from '../api'
import { tokensFrom } from '../texts'

/** Create or edit a department group: name, shared monthly token budget and its members. */
const target = defineModel<TeamGroup | 'new' | null>('target', { required: true })
const api = useTeamApi()
const members = useTeamMembers()

const form = reactive({ name: '', budget: '', memberIds: [] as string[] })
const busy = ref(false)
const isNew = ref(true)
const open = computed({ get: () => target.value !== null, set: (is) => is || (target.value = null) })

function formatBudgetInput(tokens: number | null): string {
  if (tokens === null) return ''
  if (tokens >= 1_000_000) return `${Number((tokens / 1_000_000).toFixed(3))}M`
  return `${Number((tokens / 1000).toFixed(3))}k`
}

const budgetError = computed(() => {
  const raw = form.budget.trim()
  if (!raw) return ''
  return tokensFrom(raw) === null ? t('team.limit.wrong') : ''
})

const parsedBudget = computed<number | null>(() => {
  const raw = form.budget.trim()
  return raw ? tokensFrom(raw) : null
})

const ready = computed(() => !!form.name.trim() && !budgetError.value)

watch(target, (next) => {
  if (!next) return
  isNew.value = next === 'new'
  if (next === 'new') {
    Object.assign(form, { name: '', budget: '', memberIds: [] })
  } else {
    Object.assign(form, {
      name: next.name,
      budget: formatBudgetInput(next.monthly_tokens),
      memberIds: [...next.member_ids],
    })
  }
})

function toggleMember(userId: string) {
  const idx = form.memberIds.indexOf(userId)
  if (idx >= 0) form.memberIds.splice(idx, 1)
  else form.memberIds.push(userId)
}

async function save() {
  const at = target.value
  if (!ready.value || !at) return
  busy.value = true
  const payload = {
    name: form.name.trim(),
    monthly_tokens: parsedBudget.value,
    member_ids: [...form.memberIds],
  }
  const work = at === 'new' ? api.createGroup(payload) : api.updateGroup(at.id, payload)
  const saved = await attempt(work, t('common.failed'))
  busy.value = false
  if (!saved) return
  target.value = null
  toastDone(t('common.saved'))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t(isNew ? 'team.group.add' : 'team.group.edit')" :description="t('team.group.hint')">
    <form id="tp-group-form" @submit.prevent="save">
      <TextField v-model="form.name" :label="t('common.name')" :placeholder="t('team.group.nameExample')" maxlength="80" />
      <TextField
        v-model="form.budget"
        :label="t('team.group.budget')"
        placeholder="200M"
        :hint="budgetError || t('team.group.budgetHint')"
        :error="budgetError || undefined"
      />
      <div class="field">
        <span class="label">{{ t('team.group.members') }}</span>
        <div class="member-list" role="group" :aria-label="t('team.group.members')">
          <button
            v-for="m in members.data.value ?? []"
            :key="m.user_id"
            type="button"
            class="member-chip"
            :aria-pressed="form.memberIds.includes(m.user_id)"
            @click="toggleMember(m.user_id)"
          >
            <Avatar :id="m.user_id" :name="m.display_name" small />
            <span class="tp-ellipsis">{{ m.display_name }}</span>
          </button>
        </div>
      </div>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-group-form" :loading="busy" :disabled="!ready">{{ t('common.save') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.field {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}

.label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--tp-text-muted);
}

.member-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.member-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 180px;
  padding: 4px 10px 4px 4px;
  border: 1px solid var(--tp-border);
  border-radius: 999px;
  background: var(--tp-surface);
  color: var(--tp-text-muted);
  font-size: 0.85rem;
  transition:
    border-color 0.15s,
    background-color 0.15s,
    color 0.15s;
}

.member-chip:hover {
  border-color: var(--tp-secondary);
}

.member-chip[aria-pressed='true'] {
  border-color: var(--tp-secondary);
  background: var(--tp-soft);
  color: var(--tp-text);
  font-weight: 500;
}
</style>
