<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { PROVIDER_NAMES, type OAuthProvider } from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { listText, t } from '@/shared/i18n/text'
import { formatBytes } from '@/shared/lib/format'
import AsyncState from '@/shared/ui/AsyncState.vue'
import CopyRow from '@/shared/ui/CopyRow.vue'
import { askText, confirm, splitWords } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { allowSync, putRegistration, sendTestMail, useSystem, type RegistrationMode, type RegistrationSettings } from '../api'
import SignupLinks from './SignupLinks.vue'

/** 注册与登录: how people get an account here. Administrators see it, the super administrator changes it. */
const MODES: readonly RegistrationMode[] = ['closed', 'invite', 'open']
const session = useSession()
const client = useQueryClient()
const system = useSystem()

const settings = computed(() => system.data.value?.registration)
const editable = computed(() => session.user?.platform_role === 'superadmin')
/** The code cannot be sent, so nobody could sign up. */
const mute = computed(() => settings.value?.mode !== 'closed' && !!settings.value?.email_verification && !system.data.value?.mail_configured)

async function change(part: Partial<RegistrationSettings>) {
  if (!settings.value) return
  const saved = await attempt(putRegistration({ ...settings.value, ...part }), t('common.failed'))
  if (saved) client.setQueryData(['admin-system'], saved.value)
  void client.invalidateQueries({ queryKey: ['registration'] })
}
/**
 * Without a mail server no codes can be sent; the server refuses to open sign-up with them. Without them
 * nobody knows whose an address is, so an administrator looks at each sign-up instead.
 */
async function changeMode(mode: RegistrationMode) {
  const silent = mode !== 'closed' && settings.value?.email_verification && !system.data.value?.mail_configured
  if (!silent) return change({ mode })
  const sure = await confirm({
    title: t('admin.registration.withoutMail'),
    description: t('admin.registration.withoutMailText'),
    action: t('admin.registration.withoutMailAction'),
  })
  if (sure) await change({ mode, email_verification: false, approval_required: true })
}
async function changeDomains() {
  const text = await askText({
    title: t('admin.registration.domains'),
    description: t('admin.registration.domainsHint'),
    value: settings.value?.domains.join(', ') ?? '',
    placeholder: 'example.com',
  })
  if (text !== null) await change({ domains: splitWords(text).map((d) => d.replace(/^@/, '')) })
}

async function switchSync(allowed: boolean) {
  if (await attempt(allowSync(allowed), t('common.failed'))) await client.invalidateQueries({ queryKey: ['admin-system'] })
}
const stored = computed(() => {
  const sync = system.data.value?.sync
  const kept = sync?.people ? t('sync.admin.stored', { people: sync.people, size: formatBytes(sync.size) }) : ''
  return [t('sync.admin.hint'), kept].filter(Boolean).join(' · ')
})

const testing = ref(false)
async function testMail() {
  testing.value = true
  const sent = await attempt(sendTestMail(), t('common.failed'))
  testing.value = false
  if (sent) toastDone(t('admin.registration.testSent', { email: sent.value.to }))
}

/** Each provider with its callback: the address is needed to register the app before it can be on. */
const providers = computed(() => {
  const base = system.data.value?.public_url ?? globalThis.location.origin
  return (Object.keys(PROVIDER_NAMES) as OAuthProvider[]).map((id) => ({
    id,
    on: !!system.data.value?.providers.some((p) => p.id === id),
    callback: `${base}/api/auth/oauth/${id}/callback`,
  }))
})
</script>

<template>
  <AsyncState :query="system" :what="t('admin.tab.registration')">
    <div v-if="settings && system.data.value" class="page" data-testid="registration-settings">
      <p v-if="!editable" class="tp-sub">{{ t('admin.registration.superadminOnly') }}</p>
      <div :inert="!editable">
        <SettingRow icon="key" :title="t('admin.registration.mode')" :description="t(`admin.registration.modeHint.${settings.mode}`)">
          <Segmented
            :model-value="settings.mode"
            :label="t('admin.registration.mode')"
            :options="MODES.map((value) => ({ value, label: t(`admin.registration.modes.${value}`) }))"
            @update:model-value="(mode) => mode && changeMode(mode)"
          />
        </SettingRow>
        <template v-if="settings.mode !== 'closed'">
          <SettingRow icon="mail" :title="t('admin.registration.verify')">
            <template #description>
              <span :class="{ 'tp-warn': mute }">{{ t(mute ? 'admin.registration.noMailbox' : 'admin.registration.verifyHint') }}</span>
            </template>
            <UiSwitch :model-value="settings.email_verification" :label="t('admin.registration.verify')" @update:model-value="(on) => change({ email_verification: on })" />
          </SettingRow>
          <SettingRow v-if="settings.mode === 'open'" icon="team" :title="t('admin.registration.approve')" :description="t('admin.registration.approveHint')">
            <UiSwitch :model-value="settings.approval_required" :label="t('admin.registration.approve')" @update:model-value="(on) => change({ approval_required: on })" />
          </SettingRow>
          <SettingRow
            icon="globe"
            :title="t('admin.registration.domains')"
            :description="settings.domains.length ? listText(settings.domains.map((d) => `@${d}`)) : t('admin.registration.anyDomain')"
          >
            <UiButton @click="changeDomains">{{ t('common.change') }}</UiButton>
          </SettingRow>
        </template>
      </div>

      <SettingRow
        icon="open"
        :title="t('admin.registration.codeMail')"
        :description="system.data.value.mail_configured ? (system.data.value.mail_sender ?? undefined) : t('admin.registration.codeMailOff')"
        data-testid="mail-settings"
      >
        <UiButton v-if="editable && system.data.value.mail_configured" :loading="testing" @click="testMail">{{ t('admin.registration.testMail') }}</UiButton>
      </SettingRow>

      <SignupLinks :system="system.data.value" />

      <DrawerSection :title="t('admin.registration.providers')" data-testid="provider-settings">
        <p class="tp-sub">{{ t('admin.registration.providersHint') }}</p>
        <template v-for="provider in providers" :key="provider.id">
          <SettingRow
            :icon="provider.id"
            :title="PROVIDER_NAMES[provider.id]"
            :description="provider.on ? t('admin.registration.providerOn') : t('admin.registration.providerOff', { id: provider.id.toUpperCase() })"
            dense
            :data-testid="`provider-${provider.id}`"
          />
          <CopyRow :name="t('admin.registration.callback')" :value="provider.callback" />
        </template>
        <p v-if="!system.data.value.public_url" class="tp-sub note">{{ t('admin.registration.noPublicUrl') }}</p>
      </DrawerSection>

      <DrawerSection :title="t('sync.title')" :inert="!editable">
        <SettingRow icon="cloud" :title="t('sync.admin.title')" :description="stored" data-testid="sync-allowed">
          <UiSwitch :model-value="system.data.value.sync.allowed" :label="t('sync.admin.title')" @update:model-value="switchSync" />
        </SettingRow>
      </DrawerSection>
    </div>
  </AsyncState>
</template>

<style scoped>
.page {
  max-width: 760px;
}

.page > :deep(section) {
  margin-top: 28px;
}

.note {
  margin-top: 10px;
}
</style>
