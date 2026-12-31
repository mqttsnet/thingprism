<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import type { Role } from '@/app/navigation'
import { useMembers } from '@/features/team/api'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { blankForm, formOf, goodLink, missing, payloadOf, type AnnouncementForm } from '../announcementForm'
import { DISPLAYS, LEVELS, saveAnnouncement, type AnnouncementScope, type ManagedAnnouncement } from '../api'

/** Writing an announcement, or changing one: what it says, how it shows, to whom, from when to when. */
const props = defineProps<{ scope: AnnouncementScope; workspaceId: string; item: ManagedAnnouncement | null }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ saved: [isNew: boolean] }>()

const form = reactive<AnnouncementForm>(blankForm())
const members = useMembers(() => props.workspaceId)
const saving = ref(false)
const error = ref<string | null>(null)

watch(open, (is) => {
  if (!is) return
  Object.assign(form, props.item ? formOf(props.item) : blankForm())
  error.value = null
})
watch(form, () => (error.value = null))

const title = computed(() =>
  t(props.item ? 'notifications.manager.titleEdit' : props.scope === 'system' ? 'notifications.manager.titleNewSystem' : 'notifications.publish'),
)
const levels = computed(() => LEVELS.map((value) => ({ value, label: t(`notifications.levels.${value}`) })))
const displays = computed(() => DISPLAYS.map((value) => ({ value, label: t(`notifications.displays.${value}.label`) })))
const audiences = computed(() => [
  { value: 'all' as const, label: t('notifications.manager.form.audienceAll') },
  { value: 'role' as const, label: t('notifications.manager.form.audienceRole') },
  { value: 'members' as const, label: t('notifications.manager.form.audienceMembers') },
])
const roles = computed(() =>
  (['owner', 'admin', 'member'] as Role[]).map((value) => ({ value, label: t('notifications.manager.audience.role', { role: t(`roles.${value}`) }) })),
)
const linkError = computed(() => (goodLink(form.link) ? null : t('notifications.manager.form.linkInvalid')))

function pick(id: string, on: boolean) {
  form.user_ids = on ? [...form.user_ids, id] : form.user_ids.filter((other) => other !== id)
}

async function save() {
  const lacks = missing(form)
  if (lacks) {
    error.value = t(`notifications.manager.${lacks}`)
    return
  }
  saving.value = true
  try {
    await saveAnnouncement(props.scope, props.workspaceId, payloadOf(form, props.scope), props.item?.id)
    open.value = false
    emit('saved', !props.item)
  } catch (problem) {
    error.value = errorText(problem, t('notifications.manager.notSaved'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="title" :width="700" data-testid="announcement-form">
    <form id="announcement-form" @submit.prevent="save">
      <TextField v-model="form.title" :label="t('notifications.manager.form.title')" :placeholder="t('notifications.manager.form.titlePlaceholder')" maxlength="120" name="title" autofocus />
      <TextField v-model="form.body" :label="t('notifications.manager.form.body')" :placeholder="t('notifications.manager.form.bodyPlaceholder')" :rows="5" maxlength="5000" name="body" />

      <div class="choice">
        <span class="label">{{ t('notifications.manager.form.level') }}</span>
        <Segmented v-model="form.level" :options="levels" :label="t('notifications.manager.form.level')" />
      </div>
      <div class="choice">
        <span class="label">{{ t('notifications.manager.form.display') }}</span>
        <Segmented v-model="form.display" :options="displays" :label="t('notifications.manager.form.display')" />
        <p class="tp-sub">{{ t(form.display === 'popup' ? 'notifications.manager.form.popupHint' : `notifications.displays.${form.display}.hint`) }}</p>
      </div>

      <div v-if="scope === 'workspace'" class="choice">
        <span class="label">{{ t('notifications.manager.form.audience') }}</span>
        <Segmented v-model="form.audience" :options="audiences" :label="t('notifications.manager.form.audience')" />
        <SelectField v-if="form.audience === 'role'" v-model="form.min_role" :options="roles" :label="t('notifications.manager.form.audienceRole')" hide-label />
        <fieldset v-else-if="form.audience === 'members'" class="people">
          <legend class="tp-visually-hidden">{{ t('notifications.manager.form.pickMembers') }}</legend>
          <label v-for="member in members.data.value ?? []" :key="member.user_id">
            <input type="checkbox" :checked="form.user_ids.includes(member.user_id)" @change="pick(member.user_id, ($event.target as HTMLInputElement).checked)" />
            <span>{{ member.display_name }}</span>
            <span class="tp-sub">{{ member.email }}</span>
          </label>
        </fieldset>
      </div>

      <div class="two">
        <TextField v-model="form.link" :label="t('notifications.manager.form.link')" :hint="t('notifications.manager.form.linkHint')" :error="linkError" :placeholder="t('notifications.manager.form.linkPlaceholder')" name="link" />
        <TextField v-model="form.link_label" :label="t('notifications.manager.form.linkLabel')" :placeholder="t('notifications.viewDetails')" maxlength="40" />
        <TextField v-model="form.starts" type="datetime-local" :label="t('notifications.manager.form.starts')" :hint="t('notifications.manager.form.startsHint')" />
        <TextField v-model="form.ends" type="datetime-local" :label="t('notifications.manager.form.ends')" :hint="t('notifications.manager.form.endsHint')" />
      </div>
      <SettingRow :title="t('notifications.manager.form.pinned')" dense>
        <UiSwitch v-model="form.pinned" :label="t('notifications.manager.form.pinned')" />
      </SettingRow>
    </form>
    <template #footer>
      <p v-if="error" class="tp-sub tp-warn" role="alert">{{ error }}</p>
      <UiButton kind="primary" wide type="submit" form="announcement-form" :loading="saving" data-testid="announcement-save">
        {{ t(item ? 'common.save' : 'notifications.manager.form.publish') }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
form {
  display: grid;
}

.choice {
  display: grid;
  gap: 6px;
  margin-top: 14px;
}

.choice > :deep(.segmented) {
  justify-self: start;
}

.label {
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.people {
  display: grid;
  overflow: auto;
  max-height: 180px;
  margin: 0;
  padding: 6px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

.people label {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 34px;
}

.two {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr));
  gap: 0 14px;
  align-items: start;
}
</style>
