<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput, NRadio, NRadioGroup } from 'naive-ui'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/shared/api/client'

import AuthLayout from './AuthLayout.vue'
import { useSession, type SetupForm } from './session'

const session = useSession()
const router = useRouter()

// The desktop app opens /setup#setup_token=… so local users never have to look the token up.
// A fragment is never sent to the server; drop it from the address bar once read.
const tokenFromHash = new URLSearchParams(window.location.hash.slice(1)).get('setup_token') ?? ''
if (tokenFromHash) window.history.replaceState(window.history.state, '', window.location.pathname)

const form = reactive<SetupForm>({
  setup_token: tokenFromHash,
  email: '',
  display_name: '',
  password: '',
  workspace_name: '我的工作区',
  registration: 'closed',
})

/** Who else will use this server; platform admins can change it later in 设置 → 注册与登录. */
const AUDIENCES: { value: NonNullable<SetupForm['registration']>; label: string; hint: string }[] = [
  { value: 'closed', label: '只有我和我邀请的人', hint: '不开放注册。成员通过工作区邀请加入，其他账号由管理员创建。' },
  { value: 'invite', label: '凭注册链接或注册码注册', hint: '你发出的注册链接（可限次数和有效期）才能注册，适合内测和渠道发放。' },
  { value: 'open', label: '开放注册，管理员审核', hint: '任何人都能提交注册，平台管理员审核通过后才能登录。' },
]
const submitting = ref(false)
const error = ref('')

async function submit() {
  submitting.value = true
  error.value = ''
  try {
    await session.setup(form)
    await router.replace('/')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '初始化失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthLayout title="初始化 ThingPrism" subtitle="创建超级管理员账号和第一个工作区" :width="480">
    <NForm @submit.prevent="submit">
      <NFormItem label="初始化令牌" class="with-hint">
        <NInput v-model:value="form.setup_token" :input-props="{ name: 'setup_token', autocomplete: 'off' }" />
        <template #feedback>
          <span class="hint tp-muted">
            令牌在数据目录的 <code>setup-token</code> 文件中，也会打印在服务日志里。Docker 部署可以运行
            <code>docker compose exec thingprism cat /data/setup-token</code> 查看。
          </span>
        </template>
      </NFormItem>
      <div class="pair">
        <NFormItem label="邮箱">
          <NInput v-model:value="form.email" :input-props="{ name: 'email', autocomplete: 'username', type: 'email', autocapitalize: 'off', spellcheck: false }" />
        </NFormItem>
        <NFormItem label="显示名称">
          <NInput v-model:value="form.display_name" :input-props="{ name: 'display_name' }" />
        </NFormItem>
      </div>
      <NFormItem label="密码（至少 10 位）">
        <NInput
          v-model:value="form.password"
          type="password"
          show-password-on="click"
          :input-props="{ name: 'password', autocomplete: 'new-password' }"
        />
      </NFormItem>
      <NFormItem label="工作区名称">
        <NInput v-model:value="form.workspace_name" :input-props="{ name: 'workspace_name' }" />
      </NFormItem>
      <NFormItem label="谁会使用这台 ThingPrism">
        <NRadioGroup v-model:value="form.registration" name="registration" class="audiences">
          <NRadio v-for="audience in AUDIENCES" :key="audience.value" :value="audience.value" class="audience">
            <span class="audience-label">{{ audience.label }}</span>
            <span class="hint tp-muted">{{ audience.hint }}</span>
          </NRadio>
        </NRadioGroup>
      </NFormItem>
      <NAlert v-if="error" type="error" :show-icon="false" style="margin-bottom: 20px">{{ error }}</NAlert>
      <NButton type="primary" size="large" block attr-type="submit" :loading="submitting">创建并进入</NButton>
    </NForm>
  </AuthLayout>
</template>

<style scoped>
.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.with-hint {
  margin-bottom: 10px;
}

.hint {
  font-size: 12.5px;
  line-height: 1.6;
}

code {
  font-size: 12px;
}

.audiences {
  display: grid;
  gap: 10px;
}

.audience :deep(.n-radio__label) {
  display: grid;
  gap: 2px;
}

.audience-label {
  font-weight: 600;
}

@media (max-width: 480px) {
  .pair {
    grid-template-columns: 1fr;
  }
}
</style>
