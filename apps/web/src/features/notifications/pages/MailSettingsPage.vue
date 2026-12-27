<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'

import { useSession } from '@/app/auth/session'
import { ApiError, errorText } from '@/shared/api/client'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { MAIL_PRESETS, saveMailSettings, sendTestMail, useMailSettings, type MailSettingsIn } from '../api'
import MailOutbox from '../components/MailOutbox.vue'

/**
 * The workspace's outgoing mail server. Admins fill it in once; invitations and the notification
 * digests then go out through it. A test mail uses the form as it is, before saving.
 */
const workspaceId = useWorkspaceId()
const session = useSession()
const client = useQueryClient()
const settings = useMailSettings(workspaceId)

/** The usual port of each kind of encryption. */
const PORTS: Record<MailSettingsIn['security'], string> = { ssl: '465', starttls: '587', none: '25' }
const OTHER = 'other'

const form = reactive({
  enabled: true,
  host: '',
  port: PORTS.ssl,
  security: 'ssl' as MailSettingsIn['security'],
  username: '',
  password: '',
  from_address: '',
  from_name: 'ThingPrism',
  site_url: globalThis.location.origin,
})
const testTo = ref('')
const saving = ref(false)
const testing = ref(false)
const result = ref<{ ok: boolean; text: string; detail?: string } | null>(null)

watch(
  () => settings.data.value,
  (saved) => {
    form.password = ''
    if (!saved?.configured) return
    const { enabled, host, security, username, from_address, from_name } = saved
    Object.assign(form, { enabled, host, security, username, from_address, from_name, port: String(saved.port), site_url: saved.site_url || form.site_url })
  },
  { immediate: true },
)
watch(() => session.user?.email, (email) => (testTo.value ||= email ?? ''), { immediate: true })

const presets = computed(() => [
  ...MAIL_PRESETS.map((p) => ({ value: p.key as string, label: t(`notifications.mail.presets.${p.key}.label`) })),
  { value: OTHER, label: t('notifications.mail.presetOther') },
])
const preset = computed<string>({
  get: () => MAIL_PRESETS.find((p) => p.host === form.host)?.key ?? OTHER,
  set: (key) => {
    const chosen = MAIL_PRESETS.find((p) => p.key === key)
    Object.assign(form, chosen ? { host: chosen.host, port: String(chosen.port), security: chosen.security } : { host: '' })
  },
})
const security = computed({
  get: () => form.security,
  set: (value) => {
    // The usual port for each, unless the admin typed another one.
    if (Object.values(PORTS).includes(form.port)) form.port = PORTS[value]
    form.security = value
  },
})
const securities = computed(() => [
  { value: 'ssl' as const, label: 'SSL/TLS' },
  { value: 'starttls' as const, label: 'STARTTLS' },
  { value: 'none' as const, label: t('notifications.mail.securityNone') },
])

const port = computed(() => (/^\d{1,5}$/.test(form.port.trim()) ? Number(form.port) : 0))
const portError = computed(() => (port.value >= 1 && port.value <= 65535 ? null : t('notifications.mail.badPort')))
const complete = computed(() => !!form.host.trim() && !!form.from_address.trim() && !portError.value)

const body = (): MailSettingsIn => ({
  enabled: form.enabled,
  host: form.host.trim(),
  port: port.value,
  security: form.security,
  username: form.username.trim(),
  // Empty keeps the saved password; there is no way to clear it by accident.
  password: form.password || null,
  from_address: form.from_address.trim(),
  from_name: form.from_name.trim(),
  site_url: form.site_url.trim(),
})

async function save() {
  saving.value = true
  const saved = await attempt(saveMailSettings(workspaceId.value, body()), t('notifications.mail.notSaved'))
  saving.value = false
  if (!saved) return
  client.setQueryData(['mail-settings', workspaceId.value], saved.value)
  toastDone(t(saved.value.enabled ? 'notifications.mail.savedOn' : 'notifications.mail.savedOff'))
}

/** What the mail server answered stays on the page: it has to be read next to the form. */
async function test() {
  testing.value = true
  result.value = null
  try {
    const { sent_to: to } = await sendTestMail(workspaceId.value, body(), testTo.value.trim())
    result.value = { ok: true, text: t('notifications.mail.test.sent', { to }) }
  } catch (error) {
    const details = error instanceof ApiError ? (error.details as { detail?: string } | null) : null
    result.value = { ok: false, text: errorText(error, t('notifications.mail.test.failed')), detail: details?.detail || undefined }
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <div class="mail" data-testid="mail-settings">
    <AsyncState :query="settings" :what="t('notifications.mail.title')">
      <p class="tp-sub">{{ t('notifications.mail.intro') }}</p>
      <form @submit.prevent="save">
        <PillFilter v-model="preset" :options="presets" :label="t('notifications.mail.presetsLabel')" />
        <p v-if="preset !== OTHER" class="tp-sub">{{ t(`notifications.mail.presets.${preset}.hint`) }}</p>
        <div class="line">
          <TextField v-model="form.host" :label="t('notifications.mail.host')" placeholder="smtp.example.com" mono class="wide" />
          <TextField v-model="form.port" :label="t('notifications.mail.port')" :error="portError" inputmode="numeric" mono />
        </div>
        <Segmented v-model="security" :options="securities" :label="t('notifications.mail.security')" />
        <div class="line">
          <TextField v-model="form.username" :label="t('notifications.mail.username')" :placeholder="t('notifications.mail.usernamePlaceholder')" />
          <TextField
            v-model="form.password"
            type="password"
            autocomplete="new-password"
            :label="t('notifications.mail.password')"
            :placeholder="t(settings.data.value?.password_set ? 'notifications.mail.passwordKept' : 'notifications.mail.passwordHint')"
          />
        </div>
        <div class="line">
          <TextField v-model="form.from_address" type="email" :label="t('notifications.mail.from')" placeholder="notice@example.com" />
          <TextField v-model="form.from_name" :label="t('notifications.mail.fromName')" placeholder="ThingPrism" />
        </div>
        <TextField v-model="form.site_url" type="url" :label="t('notifications.mail.siteUrl')" :hint="t('notifications.mail.siteUrlHint')" placeholder="https://thingprism.example.com" mono />
        <SettingRow :title="t('notifications.mail.enabled')" :description="t('notifications.mail.enabledHint')">
          <UiSwitch v-model="form.enabled" :label="t('notifications.mail.enabled')" data-testid="mail-enabled" />
        </SettingRow>
        <UiButton kind="primary" type="submit" :loading="saving" :disabled="!complete" data-testid="mail-save">{{ t('notifications.mail.save') }}</UiButton>
      </form>

      <h2 class="tp-heading">{{ t('notifications.mail.test.title') }}</h2>
      <form class="line test" @submit.prevent="test">
        <TextField v-model="testTo" type="email" :label="t('notifications.mail.test.toLabel')" hide-label :placeholder="t('notifications.mail.test.to')" class="wide" />
        <UiButton type="submit" :loading="testing" :disabled="!complete || !testTo.trim()" data-testid="mail-test">{{ t('notifications.mail.test.send') }}</UiButton>
      </form>
      <p class="tp-sub hint">{{ t('notifications.mail.test.hint') }}</p>
      <Banner v-if="result" :icon="result.ok ? 'check' : 'warn'" :role="result.ok ? 'status' : 'alert'" data-testid="mail-test-result">
        <b>{{ result.text }}</b>
        <span v-if="result.detail" class="tp-sub reply">{{ t('notifications.mail.test.reply', { detail: result.detail }) }}</span>
      </Banner>

      <h2 class="tp-heading">{{ t('notifications.mail.outbox.title') }}</h2>
      <MailOutbox :workspace-id="workspaceId" />
    </AsyncState>
  </div>
</template>

<style scoped>
.mail {
  max-width: 640px;
  padding: 8px 6px 24px 4px;
}

form {
  display: grid;
  margin-top: 12px;
}

form > .tp-sub {
  margin-top: 6px;
}

form > :deep(.segmented),
form > :deep(.button) {
  justify-self: start;
  margin-top: 14px;
}

.line {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(200px, 100%), 1fr));
  gap: 0 14px;
  align-items: start;
}

.line:has(.wide) {
  grid-template-columns: minmax(0, 1fr) 120px;
}

.test:has(.wide) {
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  margin-top: 0;
}

.hint {
  margin: 6px 0 12px;
}

h2 {
  margin: 28px 0 10px;
}

.reply {
  display: block;
  margin-left: 0;
  overflow-wrap: anywhere;
}
</style>
