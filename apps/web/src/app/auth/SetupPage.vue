<script setup lang="ts">
import { NAlert, NButton, NCard, NForm, NFormItem, NInput, NText } from 'naive-ui'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/shared/api/client'

import { useSession, type SetupForm } from './session'

const session = useSession()
const router = useRouter()

const form = reactive<SetupForm>({
  setup_token: '',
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
  <div class="center">
    <NCard title="初始化 ThingPrism" style="width: 440px">
      <NText depth="3">
        创建第一个管理员账号。初始化令牌写在数据目录的 <code>setup-token</code> 文件中，也会打印在服务日志里。
      </NText>
      <NForm style="margin-top: 16px" @submit.prevent="submit">
        <NFormItem label="初始化令牌">
          <NInput v-model:value="form.setup_token" :input-props="{ autocomplete: 'off' }" />
        </NFormItem>
        <NFormItem label="邮箱">
          <NInput v-model:value="form.email" :input-props="{ autocomplete: 'username' }" />
        </NFormItem>
        <NFormItem label="显示名称">
          <NInput v-model:value="form.display_name" />
        </NFormItem>
        <NFormItem label="密码（至少 10 位）">
          <NInput
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            :input-props="{ autocomplete: 'new-password' }"
          />
        </NFormItem>
        <NFormItem label="工作区名称">
          <NInput v-model:value="form.workspace_name" />
        </NFormItem>
        <NAlert v-if="error" type="error" :show-icon="false" style="margin-bottom: 16px">{{ error }}</NAlert>
        <NButton type="primary" block attr-type="submit" :loading="submitting">创建并进入</NButton>
      </NForm>
    </NCard>
  </div>
</template>

<style scoped>
.center {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 16px;
}
</style>
