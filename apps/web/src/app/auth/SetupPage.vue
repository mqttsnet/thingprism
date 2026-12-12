<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput } from 'naive-ui'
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
})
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
  <AuthLayout title="初始化 ThingPrism" subtitle="创建第一个管理员账号和工作区" :width="480">
    <NForm @submit.prevent="submit">
      <NFormItem label="初始化令牌" class="with-hint">
        <NInput v-model:value="form.setup_token" :input-props="{ name: 'setup_token', autocomplete: 'off' }" />
        <template #feedback>
          <span class="hint tp-muted">令牌在数据目录的 <code>setup-token</code> 文件中，也会打印在服务日志里。</span>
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

@media (max-width: 480px) {
  .pair {
    grid-template-columns: 1fr;
  }
}
</style>
