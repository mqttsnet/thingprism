<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { reactive, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { createSignupLink } from '../api'

/** A new sign-up link: for how many people and how long. It is copied as soon as it is made. */
const DAYS = ['7', '30', '90', ''] as const
const EMPTY = { note: '', uses: '', days: '30' }
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ created: [code: string] }>()
const client = useQueryClient()
const form = reactive({ ...EMPTY })
const busy = ref(false)
watch(open, (is) => is && Object.assign(form, EMPTY))

async function create() {
  busy.value = true
  const uses = Number.parseInt(form.uses, 10)
  const made = await attempt(
    createSignupLink({ note: form.note.trim(), max_uses: uses > 0 ? uses : null, days: form.days ? Number(form.days) : null }),
    t('common.failed'),
  )
  busy.value = false
  if (!made) return
  open.value = false
  void client.invalidateQueries({ queryKey: ['admin-signup-links'] })
  if (made.value.code) emit('created', made.value.code)
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('admin.link.add')" :description="t('admin.link.addHint')">
    <form id="tp-new-link" @submit.prevent="create">
      <TextField v-model="form.note" :label="t('admin.link.note')" :placeholder="t('admin.link.noteHint')" maxlength="80" autofocus />
      <div class="pair">
        <TextField v-model="form.uses" type="number" min="1" :label="t('admin.link.uses')" :placeholder="t('admin.workspace.noLimit')" />
        <SelectField
          v-model="form.days"
          :label="t('admin.link.days')"
          :options="DAYS.map((value) => ({ value, label: value ? t('admin.link.forDays', { count: Number(value) }) : t('securityEvent.forever') }))"
        />
      </div>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-new-link" :loading="busy">{{ t('admin.link.create') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}
</style>
