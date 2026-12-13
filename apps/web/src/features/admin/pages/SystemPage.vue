<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NForm,
  NFormItem,
  NInput,
  NRadio,
  NRadioGroup,
  NResult,
  NSwitch,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { PROVIDER_ICONS, PROVIDER_NAMES, type OAuthProvider } from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { platformAtLeast } from '@/app/navigation'
import { ApiError } from '@/shared/api/client'

import { putRegistration, sendTestMail, useSystem, type RegistrationMode } from '../api'

/**
 * How people get an account on this installation, and the sign-in services it uses. Platform admins
 * see it; super admins change it.
 */
const session = useSession()
const route = useRoute()
const message = useMessage()
const queryClient = useQueryClient()
const isAdmin = computed(() => platformAtLeast(session.user?.platform_role, 'admin'))
const isSuperadmin = computed(() => session.user?.platform_role === 'superadmin')
const system = useSystem()

const MODES: { value: RegistrationMode; label: string; hint: string }[] = [
  { value: 'closed', label: '不开放注册', hint: '登录页没有注册入口。账号由平台管理员新建，或通过工作区邀请加入。' },
  { value: 'invite', label: '凭注册链接或注册码', hint: '只有拿到「注册链接」的人才能注册，适合内测、渠道发放或 App 内注册。' },
  { value: 'open', label: '开放注册', hint: '任何人都能在登录页注册。可以要求管理员审核后才能登录。' },
]

const form = reactive({ mode: 'closed' as RegistrationMode, email_verification: true, approval_required: true, domains: '' })
watch(
  () => system.data.value?.registration,
  (value) => {
    if (!value) return
    Object.assign(form, {
      mode: value.mode,
      email_verification: value.email_verification,
      approval_required: value.approval_required,
      domains: value.domains.join(', '),
    })
  },
  { immediate: true },
)

const mailMissing = computed(() => !system.data.value?.mail_configured)
const blocked = computed(() => form.mode !== 'closed' && form.email_verification && mailMissing.value)

const saving = ref(false)
async function save() {
  saving.value = true
  try {
    const saved = await putRegistration({
      mode: form.mode,
      email_verification: form.email_verification,
      approval_required: form.approval_required,
      domains: form.domains.split(/[\s,，、;；]+/).filter(Boolean),
    })
    queryClient.setQueryData(['admin-system'], saved)
    await queryClient.invalidateQueries({ queryKey: ['registration'] })
    message.success(`已保存：${MODES.find((m) => m.value === saved.registration.mode)?.label}`)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    saving.value = false
  }
}

const testing = ref(false)
async function testMail() {
  testing.value = true
  try {
    const sent = await sendTestMail()
    message.success(`测试邮件已发到 ${sent.to}，请查收`)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '发送失败', { duration: 8000 })
  } finally {
    testing.value = false
  }
}

const callbackBase = computed(() => system.data.value?.public_url ?? globalThis.location.origin)
/** Every provider with its callback: the address is needed to register the app before it is on. */
const providers = computed(() =>
  (Object.keys(PROVIDER_NAMES) as OAuthProvider[]).map((id) => ({
    id,
    name: PROVIDER_NAMES[id],
    enabled: !!system.data.value?.providers.some((p) => p.id === id),
  })),
)
</script>

<template>
  <NResult v-if="!isAdmin" status="403" title="需要平台管理员权限" description="只有平台管理员可以查看注册与登录设置。" />
  <div v-else-if="system.data.value" class="sections">
    <NCard title="用户注册" data-testid="registration-settings">
      <p class="tp-muted intro">
        新用户注册后会得到一个属于自己的工作区，开通的功能按
        <RouterLink :to="{ name: 'settings-workspaces', params: route.params }">工作区与功能</RouterLink>
        里的默认设置；加入别人的工作区需要对方邀请。
      </p>
      <NAlert v-if="!isSuperadmin" type="info" :bordered="false" class="alert">只有超级管理员可以修改这些设置。</NAlert>
      <NForm label-placement="top" class="form" :disabled="!isSuperadmin">
        <NFormItem label="注册方式">
          <NRadioGroup v-model:value="form.mode" name="registration-mode" class="modes">
            <NRadio v-for="mode in MODES" :key="mode.value" :value="mode.value" class="mode">
              <span class="mode-label">{{ mode.label }}</span>
              <span class="tp-muted small">{{ mode.hint }}</span>
            </NRadio>
          </NRadioGroup>
        </NFormItem>
        <template v-if="form.mode !== 'closed'">
          <NFormItem v-if="form.mode === 'invite'" :show-label="false">
            <span class="tp-muted small">
              在 <RouterLink :to="{ name: 'settings-signup-links', params: route.params }">注册链接</RouterLink> 里生成链接，可以限制人数和有效期。
            </span>
          </NFormItem>
          <NFormItem v-if="form.mode === 'open'" label="注册后需要管理员审核" feedback="审核通过前不能登录；通过注册链接注册的人不用审核">
            <NSwitch v-model:value="form.approval_required" aria-label="注册后需要管理员审核" />
          </NFormItem>
          <NFormItem label="用邮箱验证码确认邮箱" feedback="需要发信服务；关闭后任何人都能用别人的邮箱注册，建议配合审核使用">
            <NSwitch v-model:value="form.email_verification" aria-label="用邮箱验证码确认邮箱" />
          </NFormItem>
          <NAlert v-if="blocked" type="warning" :bordered="false" class="alert">
            还没有配置发信服务，发不了验证码。请先设置 THINGPRISM_SMTP_HOST 等环境变量（见下方「发信服务」），或者关闭邮箱验证。
          </NAlert>
          <NFormItem label="限定邮箱域名" feedback="例如 example.com，多个用逗号分隔；留空表示不限制">
            <NInput v-model:value="form.domains" :input-props="{ 'aria-label': '限定邮箱域名' }" placeholder="不限制" />
          </NFormItem>
        </template>
        <NButton v-if="isSuperadmin" type="primary" :loading="saving" :disabled="blocked" @click="save">保存</NButton>
      </NForm>
    </NCard>

    <NCard title="发信服务" data-testid="mail-settings">
      <div class="status">
        <NTag v-if="system.data.value.mail_configured" type="success" :bordered="false">已配置</NTag>
        <NTag v-else :bordered="false">未配置</NTag>
        <span v-if="system.data.value.mail_sender" class="tp-muted">发件人 {{ system.data.value.mail_sender }}</span>
      </div>
      <p class="tp-muted intro">
        验证码邮件通过 SMTP 发送，由部署时的环境变量配置：THINGPRISM_SMTP_HOST、THINGPRISM_SMTP_PORT、THINGPRISM_SMTP_SECURITY（starttls、ssl 或 none）、THINGPRISM_SMTP_USERNAME、THINGPRISM_SMTP_PASSWORD 和 THINGPRISM_MAIL_FROM。
      </p>
      <NButton v-if="isSuperadmin" secondary :loading="testing" :disabled="!system.data.value.mail_configured" @click="testMail">
        给我发一封测试邮件
      </NButton>
    </NCard>

    <NCard title="第三方登录" data-testid="provider-settings">
      <ul class="providers">
        <li v-for="provider in providers" :key="provider.id" :data-testid="`provider-${provider.id}`">
          <component :is="PROVIDER_ICONS[provider.id]" :size="20" stroke="1.6" />
          <strong>{{ provider.name }}</strong>
          <NTag v-if="provider.enabled" size="small" type="success" :bordered="false">已开启</NTag>
          <NTag v-else size="small" :bordered="false">未开启</NTag>
          <span class="callback tp-muted">回调地址 <code>{{ callbackBase }}/api/auth/oauth/{{ provider.id }}/callback</code></span>
        </li>
      </ul>
      <p class="tp-muted intro">
        由环境变量 THINGPRISM_GOOGLE_CLIENT_ID / THINGPRISM_GOOGLE_CLIENT_SECRET、THINGPRISM_GITHUB_CLIENT_ID / THINGPRISM_GITHUB_CLIENT_SECRET 开启，在 Google 或 GitHub 中登记上面的回调地址。第三方账号不会自动创建用户，只能登录已有用户或由用户自己绑定。
      </p>
      <NAlert v-if="!system.data.value.public_url" type="info" :bordered="false">
        没有设置 THINGPRISM_PUBLIC_URL，回调地址按访问地址推算。部署在 HTTPS 反向代理后面时请设置它。
      </NAlert>
    </NCard>
  </div>
</template>

<style scoped>
.sections {
  display: grid;
  gap: 16px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
  line-height: 1.7;
}

.alert {
  margin-bottom: 12px;
}

.form {
  max-width: 560px;
}

.modes {
  display: grid;
  gap: 10px;
}

.mode :deep(.n-radio__label) {
  display: grid;
  gap: 2px;
}

.mode-label {
  font-weight: 600;
}

.small {
  font-size: 12.5px;
  line-height: 1.6;
}

.status {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.providers {
  margin: 0 0 12px;
  padding: 0;
  list-style: none;
}

.providers li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
}

.callback {
  font-size: 12.5px;
}

code {
  font-size: 12px;
  overflow-wrap: anywhere;
}
</style>
