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

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

import {
  DELIVERY_STATUS,
  MAIL_KINDS,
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
    message.success(saved.enabled ? '已保存，邮件服务已启用' : '已保存，邮件服务未启用')
  } catch (error) {
    message.error(problem(error, '保存失败').text)
  } finally {
    saving.value = false
  }
}

async function test() {
  testing.value = true
  testResult.value = null
  try {
    const result = await sendTestMail(workspaceId.value, body(), testTo.value.trim())
    testResult.value = { ok: true, text: `测试邮件已发给 ${result.sent_to}，请查收（也看看垃圾邮件）。` }
  } catch (error) {
    testResult.value = { ok: false, ...problem(error, '发送失败') }
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <div class="page">
    <NCard data-testid="mail-settings">
      <p class="tp-muted intro">
        ThingPrism 用这里的邮箱发送成员邀请和重要通知：发布失败、结果待确认、账号需要登录或验证、执行节点离线、有人加入。
        几分钟内的通知合成一封，每个人可以在「设置 → 邮件通知」里关掉不想收的。
      </p>
      <NForm label-placement="top" class="form" @submit.prevent="save">
        <NFormItem label="常用邮箱">
          <div class="presets">
            <NButton
              v-for="p in MAIL_PRESETS"
              :key="p.key"
              size="small"
              :type="preset?.key === p.key ? 'primary' : 'default'"
              secondary
              @click="usePreset(p.key)"
            >
              {{ p.label }}
            </NButton>
          </div>
        </NFormItem>
        <NAlert v-if="preset" type="info" :bordered="false" class="alert">{{ preset.hint }}</NAlert>
        <div class="row">
          <NFormItem label="SMTP 服务器" class="grow">
            <NInput v-model:value="form.host" placeholder="smtp.example.com" :input-props="{ 'aria-label': 'SMTP 服务器' }" />
          </NFormItem>
          <NFormItem label="端口">
            <NInputNumber v-model:value="form.port" :min="1" :max="65535" :show-button="false" :input-props="{ 'aria-label': '端口' }" />
          </NFormItem>
        </div>
        <NFormItem label="加密方式">
          <NRadioGroup :value="form.security" name="security" @update:value="setSecurity">
            <NRadioButton value="ssl">SSL/TLS</NRadioButton>
            <NRadioButton value="starttls">STARTTLS</NRadioButton>
            <NRadioButton value="none">不加密</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <div class="row">
          <NFormItem label="用户名" class="grow">
            <NInput v-model:value="form.username" placeholder="通常是邮箱地址；服务器不需要登录时留空" :input-props="{ 'aria-label': '用户名' }" />
          </NFormItem>
          <NFormItem label="密码或授权码" class="grow">
            <NInput
              v-model:value="form.password"
              type="password"
              show-password-on="click"
              :placeholder="passwordSet ? '已保存，留空保持不变' : '很多邮箱要用授权码'"
              :input-props="{ 'aria-label': '密码或授权码', autocomplete: 'new-password' }"
            />
          </NFormItem>
        </div>
        <div class="row">
          <NFormItem label="发件地址" class="grow">
            <NInput v-model:value="form.from_address" placeholder="notice@example.com" :input-props="{ 'aria-label': '发件地址' }" />
          </NFormItem>
          <NFormItem label="发件人名称" class="grow">
            <NInput v-model:value="form.from_name" placeholder="ThingPrism" :input-props="{ 'aria-label': '发件人名称' }" />
          </NFormItem>
        </div>
        <NFormItem label="站点地址">
          <NInput v-model:value="form.site_url" placeholder="https://thingprism.example.com" :input-props="{ 'aria-label': '站点地址' }" />
          <template #feedback>
            <span class="tp-muted small">成员打开 ThingPrism 的地址，邮件里的邀请链接和通知链接从这里开始。</span>
          </template>
        </NFormItem>
        <NFormItem label="启用">
          <NSwitch v-model:value="form.enabled" data-testid="mail-enabled" />
          <span class="tp-muted small switch-hint">关闭后不再发送邀请邮件和通知</span>
        </NFormItem>
        <div class="actions">
          <NButton type="primary" attr-type="submit" :loading="saving" data-testid="mail-save">保存</NButton>
        </div>
      </NForm>
    </NCard>

    <NCard title="发送测试邮件" size="small">
      <div class="test">
        <NInput v-model:value="testTo" placeholder="收件地址" :input-props="{ 'aria-label': '测试收件地址' }" />
        <NButton :loading="testing" :disabled="!form.host || !form.from_address || !testTo" data-testid="mail-test" @click="test">
          发送测试邮件
        </NButton>
      </div>
      <p class="tp-muted small">用上面表单里的设置发送，不用先保存。</p>
      <NAlert v-if="testResult" :type="testResult.ok ? 'success' : 'error'" :bordered="false" data-testid="mail-test-result">
        {{ testResult.text }}
        <div v-if="testResult.detail" class="detail">服务器返回：{{ testResult.detail }}</div>
      </NAlert>
    </NCard>

    <NCard title="最近的邮件" size="small" data-testid="mail-outbox">
      <p v-if="!outbox.data.value?.length" class="tp-muted small">还没有发过邮件。</p>
      <ul v-else class="outbox">
        <li v-for="m in outbox.data.value" :key="m.id" data-testid="outbox-row">
          <NTag size="small" :bordered="false">{{ MAIL_KINDS[m.kind] ?? m.kind }}</NTag>
          <div class="what">
            <strong>{{ m.subject }}</strong>
            <span class="tp-muted small">
              {{ m.to_address }} · {{ formatDateTime(m.sent_at ?? m.created_at) }}
              <template v-if="m.attempts > 1"> · 第 {{ m.attempts }} 次尝试</template>
            </span>
            <span v-if="m.last_error && m.status !== 'sent'" class="error small">{{ m.last_error }}</span>
          </div>
          <NTag size="small" :type="DELIVERY_STATUS[m.status].tone" :bordered="false">{{ DELIVERY_STATUS[m.status].label }}</NTag>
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
