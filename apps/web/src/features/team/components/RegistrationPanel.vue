<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import { putRegistration, useSystem, type RegistrationMode, type RegistrationSettings } from '@/features/admin/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

/** How strangers become users of this installation. Platform admins see it, super admins change it. */
const session = useSession()
const { workspaceId } = useWorkspace()
const client = useQueryClient()
const system = useSystem()

const settings = computed(() => system.data.value?.registration)
const editable = computed(() => session.user?.platform_role === 'superadmin')
const MODES: readonly RegistrationMode[] = ['closed', 'invite', 'open']

async function change(part: Partial<RegistrationSettings>) {
  if (!settings.value) return
  const saved = await attempt(putRegistration({ ...settings.value, ...part }), t('common.failed'))
  if (saved) client.setQueryData(['admin-system'], saved.value)
  void client.invalidateQueries({ queryKey: ['registration'] })
}
</script>

<template>
  <AsyncState :query="system" :what="t('team.registration')">
    <div v-if="settings" class="rows" :inert="!editable">
      <SettingRow icon="key" :title="t('team.mode')" :description="t(`team.modeHint.${settings.mode}`)">
        <Segmented
          :model-value="settings.mode"
          :label="t('team.mode')"
          :options="MODES.map((value) => ({ value, label: t(`team.modes.${value}`) }))"
          @update:model-value="(mode) => mode && change({ mode })"
        />
      </SettingRow>
      <template v-if="settings.mode !== 'closed'">
        <SettingRow icon="check" :title="t('team.verifyEmail')" :description="t('team.verifyEmailHint')">
          <UiSwitch
            :model-value="settings.email_verification"
            :label="t('team.verifyEmail')"
            @update:model-value="(on) => change({ email_verification: on })"
          />
        </SettingRow>
        <SettingRow icon="team" :title="t('team.approve')" :description="t('team.approveHint')">
          <UiSwitch
            :model-value="settings.approval_required"
            :label="t('team.approve')"
            @update:model-value="(on) => change({ approval_required: on })"
          />
        </SettingRow>
      </template>
      <SettingRow icon="cloud" :title="t('team.mailbox')" :description="system.data.value?.mail_sender ?? t('team.noMailbox')" />
    </div>
    <p class="tp-sub note">
      <template v-if="!editable">{{ t('team.superadminOnly') }} · </template>
      <RouterLink :to="{ name: 'settings-registration', params: { workspaceId } }">{{ t('team.registrationMore') }}</RouterLink>
    </p>
  </AsyncState>
</template>

<style scoped>
.rows {
  max-width: 640px;
}

.note {
  margin-top: 14px;
}
</style>
