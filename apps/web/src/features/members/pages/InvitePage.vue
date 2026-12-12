<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput, NResult, NSpin } from 'naive-ui'
import { useQuery } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import AuthLayout from '@/app/auth/AuthLayout.vue'
import { useSession } from '@/app/auth/session'
import { ROLE_LABELS, type Role } from '@/app/navigation'
import { ApiError, errorText } from '@/shared/api/client'

import { acceptInvitation, getInvitation, ROLE_HINTS } from '../api'

/** An invitation link: join as the signed-in user, or create an account and join. */
const route = useRoute()
const router = useRouter()
const session = useSession()
const token = computed(() => String(route.params.token))
const info = useQuery({ queryKey: computed(() => ['invitation', token.value]), queryFn: () => getInvitation(token.value), retry: false })

const form = reactive({ email: '', display_name: '', password: '' })
const joining = ref(false)
const error = ref('')
/** The invited address already has an account: sign in, come back here and join. */
const emailTaken = ref(false)

watch(
  () => info.data.value?.email,
  (email) => {
    if (email) form.email = email
  },
  { immediate: true },
)

const UNUSABLE: Record<string, string> = {
  accepted: '这个邀请已经用过了。',
  expired: '这个邀请已经过期。',
  revoked: '这个邀请已被撤销。',
}
const usable = computed(() => info.data.value?.status === 'pending')
const loginLink = computed(() => ({ name: 'login', query: { redirect: route.fullPath } }))

async function join() {
  joining.value = true
  error.value = ''
  emailTaken.value = false
  try {
    const workspace = await acceptInvitation(token.value, session.user ? {} : { ...form, email: form.email.trim(), display_name: form.display_name.trim() })
    await session.load()
    await router.replace({ name: 'home', params: { workspaceId: workspace.id } })
  } catch (e) {
    if (e instanceof ApiError && e.code === 'email_taken') emailTaken.value = true
    else error.value = errorText(e, '加入失败，请稍后重试')
  } finally {
    joining.value = false
  }
}
</script>

<template>
  <AuthLayout title="加入工作区" :subtitle="info.data.value ? `「${info.data.value.workspace_name}」邀请你加入` : ''">
    <NSpin v-if="info.isPending.value" />
    <NResult v-else-if="info.isError.value" status="404" title="邀请链接无效" description="链接可能复制不完整，或者已经被撤销。请向管理员要一个新的链接。" />
    <template v-else-if="info.data.value">
      <p class="offer">
        {{ info.data.value.inviter_name ?? '管理员' }} 邀请你以<strong>{{ ROLE_LABELS[info.data.value.role as Role] }}</strong>身份加入：
        <span class="tp-muted">{{ ROLE_HINTS[info.data.value.role] }}</span>
      </p>
      <NAlert v-if="!usable" type="warning" :show-icon="false" data-testid="invite-unusable">
        {{ UNUSABLE[info.data.value.status] ?? '这个邀请不能再用了。' }}请向管理员要一个新的链接。
      </NAlert>
      <template v-else-if="session.user">
        <p class="signed-in">你已登录为 {{ session.user.display_name }}（{{ session.user.email }}）。</p>
        <NAlert v-if="error" type="error" :show-icon="false" class="error">{{ error }}</NAlert>
        <NButton type="primary" size="large" block :loading="joining" data-testid="invite-accept" @click="join">加入工作区</NButton>
      </template>
      <NForm v-else @submit.prevent="join">
        <NFormItem label="邮箱">
          <NInput
            v-model:value="form.email"
            :disabled="!!info.data.value.email"
            placeholder="you@example.com"
            :input-props="{ name: 'email', autocomplete: 'username', type: 'email', autocapitalize: 'off', spellcheck: false }"
          />
        </NFormItem>
        <NFormItem label="名字">
          <NInput v-model:value="form.display_name" maxlength="80" placeholder="同事们看到的名字" :input-props="{ name: 'name' }" />
        </NFormItem>
        <NFormItem label="密码">
          <NInput
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            placeholder="至少 10 个字符"
            :input-props="{ name: 'password', autocomplete: 'new-password' }"
          />
        </NFormItem>
        <NAlert v-if="emailTaken" type="info" :show-icon="false" class="error" data-testid="invite-email-taken">
          {{ form.email.trim() }} 已经有账号了。<RouterLink :to="loginLink">登录</RouterLink>后会回到这里，再点「加入工作区」。
        </NAlert>
        <NAlert v-if="error" type="error" :show-icon="false" class="error">{{ error }}</NAlert>
        <NButton
          type="primary"
          size="large"
          block
          attr-type="submit"
          :loading="joining"
          :disabled="!form.email.trim() || !form.display_name.trim() || form.password.length < 10"
          data-testid="invite-accept"
        >
          创建账号并加入
        </NButton>
        <p class="tp-muted switch">已经有账号？<RouterLink :to="loginLink">先登录</RouterLink>再加入。</p>
      </NForm>
    </template>
  </AuthLayout>
</template>

<style scoped>
.offer {
  margin: 0 0 16px;
  line-height: 1.7;
  text-align: center;
}

.signed-in {
  margin: 0 0 16px;
  text-align: center;
}

.error {
  margin-bottom: 16px;
}

.switch {
  margin: 12px 0 0;
  font-size: 13px;
  text-align: center;
}

/* The same link look as the sign-in and sign-up pages. */
.switch a,
.error a {
  color: var(--tp-primary);
  font-weight: 600;
  text-decoration: none;
}
</style>
