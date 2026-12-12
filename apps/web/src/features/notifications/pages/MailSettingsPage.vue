<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NRadioButton,
  NRadioGroup,
  NSwitch,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'
import { formatDateTimeIn } from '@/shared/lib/format'

import {
  DELIVERY_STATUS,
  MAIL_PRESETS,
  saveMailSettings,
  sendTestMail,
  useMailSettings,
  useOutbox,
  type MailSettingsIn,
} from '../api'

/**
 * The workspace's outgoing mail server. Admins fill it in once; invitations and the notification
 * digests then go out through it. A test mail uses the form as it is, before saving.
 */
const { workspaceId } = useWorkspace()
const session = useSession()
const message = useMessage()
const { t, te, locale } = useI18n()
const queryClient = useQueryClient()
const settings = useMailSettings(workspaceId)
const outbox = useOutbox(workspaceId)

const form = reactive({
  enabled: true,
  host: '',
  port: 465,
  security: 'ssl' as MailSettingsIn['security'],
  username: '',
  password: '',
  from_address: '',
  from_name: 'ThingPrism',
  site_url: window.location.origin,
})
const testTo = ref('')
const saving = ref(false)
const testing = ref(false)
const testResult = ref<{ ok: boolean; text: string; detail?: string } | null>(null)

watch(
  () => settings.data.value,
  (value) => {
    if (!value) return
    if (value.configured) {
      Object.assign(form, {
        enabled: value.enabled,
        host: value.host,
        port: value.port,
        security: value.security,
        username: value.username,
        from_address: value.from_address,
        from_name: value.from_name,
        site_url: value.site_url || window.location.origin,
      })
    }
    form.password = ''
  },
  { immediate: true },
)
watch(
  () => session.user?.email,
  (email) => {
    if (email && !testTo.value) testTo.value = email
  },
  { immediate: true },
)

const preset = computed(() => MAIL_PRESETS.find((p) => p.host === form.host))
const passwordSet = computed(() => settings.data.value?.password_set ?? false)

function usePreset(key: string) {
  const p = MAIL_PRESETS.find((x) => x.key === key)
  if (!p) return
  form.host = p.host
  form.port = p.port
  form.security = p.security
}

function setSecurity(value: MailSettingsIn['security']) {
  form.security = value
  // The usual port for each, unless the admin typed another one.
  if ([25, 465, 587].includes(form.port)) form.port = value === 'ssl' ? 465 : value === 'starttls' ? 587 : 25
}

function body(): MailSettingsIn {
  return {
    enabled: form.enabled,
    host: form.host.trim(),
    port: form.port,
    security: form.security,
    username: form.username.trim(),
    // Empty keeps the saved password; there is no way to clear it by accident.
    password: form.password ? form.password : null,
    from_address: form.from_address.trim(),
    from_name: form.from_name.trim(),
    site_url: form.site_url.trim(),
  }
}

function problem(error: unknown, fallback: string) {
  if (!(error instanceof ApiError)) return { text: fallback }
  const details = error.details as { detail?: string } | undefined
  return { text: error.message, detail: details?.detail || undefined }
}

async function save() {
  saving.value = true
  try {
    const saved = await saveMailSettings(workspaceId.value, body())
    queryClient.setQueryData(['mail-settings', workspaceId.value], saved)
    form.password = ''
    message.success(saved.enabled ? t('notifications.mail.savedOn') : t('notifications.mail.savedOff'))
  } catch (error) {
    message.error(problem(error, t('notifications.mail.notSaved')).text)
  } finally {
    saving.value = false
  }
}

async function test() {
  testing.value = true
  testResult.value = null
  try {
    const result = await sendTestMail(workspaceId.value, body(), testTo.value.trim())
    testResult.value = { ok: true, text: t('notifications.mail.test.sent', { to: result.sent_to }) }
  } catch (error) {
    testResult.value = { ok: false, ...problem(error, t('notifications.mail.test.failed')) }
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <div class="page">
    <NCard data-testid="mail-settings">
      <p class="tp-muted intro">
        {{ t('notifications.mail.intro') }}
      </p>
      <NForm label-placement="top" class="form" @submit.prevent="save">
        <NFormItem :label="t('notifications.mail.presetsLabel')">
          <div class="presets">
            <NButton
              v-for="p in MAIL_PRESETS"
              :key="p.key"
              size="small"
              :type="preset?.key === p.key ? 'primary' : 'default'"
              secondary
              @click="usePreset(p.key)"
            >
              {{ t(`notifications.mail.presets.${p.key}.label`) }}
            </NButton>
          </div>
        </NFormItem>
        <NAlert v-if="preset" type="info" :bordered="false" class="alert">
          {{ t(`notifications.mail.presets.${preset.key}.hint`) }}
        </NAlert>
        <div class="row">
          <NFormItem :label="t('notifications.mail.host')" class="grow">
            <NInput v-model:value="form.host" placeholder="smtp.example.com" :input-props="{ 'aria-label': t('notifications.mail.host') }" />
          </NFormItem>
          <NFormItem :label="t('notifications.mail.port')">
            <NInputNumber v-model:value="form.port" :min="1" :max="65535" :show-button="false" :input-props="{ 'aria-label': t('notifications.mail.port') }" />
          </NFormItem>
        </div>
        <NFormItem :label="t('notifications.mail.security')">
          <NRadioGroup :value="form.security" name="security" @update:value="setSecurity">
            <NRadioButton value="ssl">SSL/TLS</NRadioButton>
            <NRadioButton value="starttls">STARTTLS</NRadioButton>
            <NRadioButton value="none">{{ t('notifications.mail.securityNone') }}</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <div class="row">
          <NFormItem :label="t('notifications.mail.username')" class="grow">
            <NInput
              v-model:value="form.username" :placeholder="t('notifications.mail.usernamePlaceholder')"
              :input-props="{ 'aria-label': t('notifications.mail.username') }"
            />
          </NFormItem>
          <NFormItem :label="t('notifications.mail.password')" class="grow">
            <NInput
              v-model:value="form.password"
              type="password"
              show-password-on="click"
              :placeholder="passwordSet ? t('notifications.mail.passwordKept') : t('notifications.mail.passwordHint')"
              :input-props="{ 'aria-label': t('notifications.mail.password'), autocomplete: 'new-password' }"
            />
          </NFormItem>
        </div>
        <div class="row">
          <NFormItem :label="t('notifications.mail.from')" class="grow">
            <NInput v-model:value="form.from_address" placeholder="notice@example.com" :input-props="{ 'aria-label': t('notifications.mail.from') }" />
          </NFormItem>
          <NFormItem :label="t('notifications.mail.fromName')" class="grow">
            <NInput v-model:value="form.from_name" placeholder="ThingPrism" :input-props="{ 'aria-label': t('notifications.mail.fromName') }" />
          </NFormItem>
        </div>
        <NFormItem :label="t('notifications.mail.siteUrl')">
          <NInput v-model:value="form.site_url" placeholder="https://thingprism.example.com" :input-props="{ 'aria-label': t('notifications.mail.siteUrl') }" />
          <template #feedback>
            <span class="tp-muted small">{{ t('notifications.mail.siteUrlHint') }}</span>
          </template>
        </NFormItem>
        <NFormItem :label="t('notifications.mail.enabled')">
          <NSwitch v-model:value="form.enabled" data-testid="mail-enabled" />
          <span class="tp-muted small switch-hint">{{ t('notifications.mail.enabledHint') }}</span>
        </NFormItem>
        <div class="actions">
          <NButton type="primary" attr-type="submit" :loading="saving" data-testid="mail-save">
            {{ t('notifications.mail.save') }}
          </NButton>
        </div>
      </NForm>
    </NCard>

    <NCard :title="t('notifications.mail.test.title')" size="small">
      <div class="test">
        <NInput
          v-model:value="testTo" :placeholder="t('notifications.mail.test.to')"
          :input-props="{ 'aria-label': t('notifications.mail.test.toLabel') }"
        />
        <NButton :loading="testing" :disabled="!form.host || !form.from_address || !testTo" data-testid="mail-test" @click="test">
          {{ t('notifications.mail.test.send') }}
        </NButton>
      </div>
      <p class="tp-muted small">{{ t('notifications.mail.test.hint') }}</p>
      <NAlert v-if="testResult" :type="testResult.ok ? 'success' : 'error'" :bordered="false" data-testid="mail-test-result">
        {{ testResult.text }}
        <div v-if="testResult.detail" class="detail">{{ t('notifications.mail.test.reply', { detail: testResult.detail }) }}</div>
      </NAlert>
    </NCard>

    <NCard :title="t('notifications.mail.outbox.title')" size="small" data-testid="mail-outbox">
      <p v-if="!outbox.data.value?.length" class="tp-muted small">{{ t('notifications.mail.outbox.empty') }}</p>
      <ul v-else class="outbox">
        <li v-for="m in outbox.data.value" :key="m.id" data-testid="outbox-row">
          <NTag size="small" :bordered="false">{{ te(`notifications.mail.kinds.${m.kind}`) ? t(`notifications.mail.kinds.${m.kind}`) : m.kind }}</NTag>
          <div class="what">
            <strong>{{ m.subject }}</strong>
            <span class="tp-muted small">
              {{ m.to_address }} · {{ formatDateTimeIn(locale, m.sent_at ?? m.created_at) }}
              <template v-if="m.attempts > 1"> · {{ t('notifications.mail.outbox.attempt', { count: m.attempts }) }}</template>
            </span>
            <span v-if="m.last_error && m.status !== 'sent'" class="error small">{{ m.last_error }}</span>
          </div>
          <NTag size="small" :type="DELIVERY_STATUS[m.status].tone" :bordered="false">{{ t(`notifications.mail.status.${m.status}`) }}</NTag>
        </li>
      </ul>
    </NCard>
  </div>
</template>

<style scoped>
.page {
  display: grid;
  gap: 16px;
}

.intro {
  margin: 0 0 16px;
  font-size: 13px;
  line-height: 1.7;
}

.form {
  max-width: 640px;
}

.presets {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.alert {
  margin-bottom: 16px;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 0 16px;
}

.grow {
  flex: 1 1 220px;
}

.small {
  font-size: 12px;
}

.switch-hint {
  margin-left: 10px;
}

.actions {
  display: flex;
  gap: 8px;
}

.test {
  display: flex;
  gap: 8px;
  max-width: 520px;
  margin-bottom: 6px;
}

.detail {
  margin-top: 4px;
  font-size: 12px;
  word-break: break-all;
}

.outbox {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.outbox li {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.what {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.what strong {
  overflow: hidden;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.error {
  color: var(--tp-error);
}
</style>
