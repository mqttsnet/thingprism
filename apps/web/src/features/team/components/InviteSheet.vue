<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useMailSettings } from '@/features/notifications/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { createInvitation, invitationLink, type MemberRole } from '../api'

/** Invite somebody by e-mail, or with a link to pass on. */
const open = defineModel<boolean>('open', { required: true })

const DAYS = 7
const { workspaceId, role, isAdmin } = useWorkspace()
const client = useQueryClient()
const mail = useMailSettings(workspaceId, isAdmin)

const form = reactive({ email: '', role: 'member' as MemberRole })
const created = ref<{ link: string; mailedTo: string | null } | null>(null)
const saving = ref(false)

const canMail = computed(() => !!mail.data.value?.enabled && !!mail.data.value.site_url)
const willMail = computed(() => canMail.value && !!form.email.trim())
const roles = computed(() =>
  (role.value === 'owner' ? (['member', 'viewer', 'admin'] as const) : (['member', 'viewer'] as const)).map((value) => ({
    value: value as MemberRole,
    label: t(`roles.${value}`),
  })),
)

watch(open, (is) => {
  if (!is) return
  Object.assign(form, { email: '', role: 'member' })
  created.value = null
})

async function invite() {
  saving.value = true
  const result = await attempt(
    createInvitation(workspaceId.value, {
      role: form.role,
      email: form.email.trim() || null,
      note: '',
      days: DAYS,
      send_email: willMail.value,
    }),
    t('common.failed'),
  )
  saving.value = false
  if (!result) return
  const { token, email, email_delivery: delivery } = result.value
  created.value = { link: invitationLink(token), mailedTo: delivery ? email : null }
  await client.invalidateQueries({ queryKey: ['invitations', workspaceId.value] })
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t(created ? 'team.linkTitle' : 'team.inviteTitle')"
    :description="created?.mailedTo ? t('team.mailed', { email: created.mailedTo }) : t(created ? 'team.linkHint' : 'team.inviteHint')"
  >
    <CopyRow v-if="created" :name="t('team.link')" :value="created.link" data-testid="invite-link" />
    <form v-else id="tp-invite" @submit.prevent="invite">
      <TextField
        v-model="form.email"
        type="email"
        :label="t('team.email')"
        placeholder="name@example.com"
        :hint="t(canMail ? 'team.emailHintMail' : 'team.emailHintNoMail')"
        autofocus
      />
      <p class="tp-sub label">{{ t('team.role') }}</p>
      <Segmented v-model="form.role" :options="roles" :label="t('team.role')" fill />
      <p class="tp-sub hint">{{ t(`team.roleHint.${form.role}`) }}</p>
    </form>
    <template #footer>
      <UiButton v-if="created" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
      <UiButton v-else kind="primary" wide type="submit" form="tp-invite" :loading="saving" data-testid="invite-create">
        {{ t(willMail ? 'team.send' : 'team.createLink') }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.label {
  margin: 14px 0 5px;
}

.hint {
  margin-top: 6px;
}
</style>
