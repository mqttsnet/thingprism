<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NButton, NCard, NForm, NFormItem, NInput, NResult, NSwitch, NTag, useMessage } from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { PROVIDER_ICONS } from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { ApiError } from '@/shared/api/client'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { putRegistration, sendTestMail, useSystem } from '../api'

const session = useSession()
const message = useMessage()
const queryClient = useQueryClient()
const isSuperadmin = computed(() => session.user?.is_superadmin ?? false)
const system = useSystem()

const form = reactive({ open: false, domains: '' })
watch(
  () => system.data.value?.registration,
  (value) => {
    if (!value) return
    form.open = value.open
    form.domains = value.domains.join(', ')
  },
  { immediate: true },
)

const saving = ref(false)
async function save() {
  saving.value = true
  try {
    const saved = await putRegistration({
      open: form.open,
      domains: form.domains.split(/[\s,，、;；]+/).filter(Boolean),
    })
    queryClient.setQueryData(['admin-system'], saved)
    await queryClient.invalidateQueries({ queryKey: ['registration'] })
    message.success(saved.registration.open ? '已开放注册' : '已关闭注册')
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
</script>

<template>
  <PageHeader title="注册与登录" :trail="['系统管理']" />
  <NResult v-if="!isSuperadmin" status="403" title="需要超级管理员权限" description="只有超级管理员可以修改注册与登录设置。" />
  <div v-else-if="system.data.value" class="sections">
    <NCard title="用户注册" data-testid="registration-settings">
      <p class="tp-muted intro">
        开放后，登录页会出现「注册」入口。新用户用邮箱验证码注册，会得到一个属于自己的工作区；加入别人的工作区需要对方邀请。
      </p>
      <NAlert v-if="!system.data.value.mail_configured" type="warning" :bordered="false" class="alert">
        还没有配置发信服务，不能开放注册。请先设置 THINGPRISM_SMTP_HOST 等环境变量，见下方「发信服务」。
      </NAlert>
      <NForm label-placement="top" class="form">
        <NFormItem label="允许用邮箱验证码注册">
          <NSwitch
            v-model:value="form.open"
            aria-label="允许用邮箱验证码注册"
            :disabled="!system.data.value.mail_configured && !form.open"
          />
        </NFormItem>
        <NFormItem label="限定邮箱域名" feedback="例如 example.com，多个用逗号分隔；留空表示不限制">
          <NInput v-model:value="form.domains" :input-props="{ 'aria-label': '限定邮箱域名' }" placeholder="不限制" />
        </NFormItem>
        <NButton type="primary" :loading="saving" @click="save">保存</NButton>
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
      <NButton secondary :loading="testing" :disabled="!system.data.value.mail_configured" @click="testMail">
        给我发一封测试邮件
      </NButton>
    </NCard>

    <NCard title="第三方登录" data-testid="provider-settings">
      <ul v-if="system.data.value.providers.length" class="providers">
        <li v-for="provider in system.data.value.providers" :key="provider.id">
          <component :is="PROVIDER_ICONS[provider.id]" :size="20" stroke="1.6" />
          <strong>{{ provider.name }}</strong>
          <NTag size="small" type="success" :bordered="false">已开启</NTag>
          <code class="tp-muted">{{ callbackBase }}/api/auth/oauth/{{ provider.id }}/callback</code>
        </li>
      </ul>
      <p v-else class="tp-muted intro">还没有开启 Google 或 GitHub 登录。</p>
      <p class="tp-muted intro">
        由环境变量 THINGPRISM_GOOGLE_CLIENT_ID / THINGPRISM_GOOGLE_CLIENT_SECRET、THINGPRISM_GITHUB_CLIENT_ID / THINGPRISM_GITHUB_CLIENT_SECRET 开启，在 Google 或 GitHub 中登记上面的回调地址。第三方账号不会自动创建用户，只能登录已有用户或由用户自己绑定。
      </p>
      <NAlert v-if="system.data.value.providers.length && !system.data.value.public_url" type="info" :bordered="false">
        没有设置 THINGPRISM_PUBLIC_URL，回调地址按访问地址推算。部署在 HTTPS 反向代理后面时请设置它。
      </NAlert>
    </NCard>
  </div>
</template>

<style scoped>
.sections {
  display: grid;
  gap: 16px;
  max-width: 920px;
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
  max-width: 520px;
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

code {
  font-size: 12px;
  overflow-wrap: anywhere;
}
</style>
