<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useMailSettings } from '@/features/notifications/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import CopyRow from '@/shared/ui/CopyRow.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { createInvitation, invitationLink, useShares, type MemberRole } from '../api'
import { shareIcon, shareKey, shareName } from '../texts'

/** Invite somebody by e-mail, or with a link to pass on. What they get is chosen here, once. */
const open = defineModel<boolean>('open', { required: true })

const DAYS = 7
const { workspaceId, role, isAdmin } = useWorkspace()
const client = useQueryClient()
const mail = useMailSettings(workspaceId, isAdmin)

const form = reactive({ email: '', role: 'member' as MemberRole })
const shares = useShares(isAdmin)
/** Keys of what they get. A seat is for one known person, so it is given afterwards. */
const given = ref<string[]>([])
const offered = computed(() => (shares.data.value ?? []).filter((thing) => thing.kind !== 'seat'))
const give = (key: string, on: boolean) => (given.value = on ? [...given.value, key] : given.value.filter((k) => k !== key))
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
  // What the team shares is what people are invited for.
  given.value = offered.value.filter((thing) => thing.kind !== 'proxy').map(shareKey)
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
      shares: offered.value.filter((thing) => given.value.includes(shareKey(thing))).map(({ kind, target_id }) => ({ kind, target_id })),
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
      <template v-if="offered.length">
        <p class="tp-sub label">{{ t('team.give') }}</p>
        <SettingRow v-for="thing in offered" :key="shareKey(thing)" :icon="shareIcon(thing)" :title="shareName(thing)" dense>
          <UiSwitch :model-value="given.includes(shareKey(thing))" :label="shareName(thing)" @update:model-value="(on) => give(shareKey(thing), on)" />
        </SettingRow>
      </template>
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
