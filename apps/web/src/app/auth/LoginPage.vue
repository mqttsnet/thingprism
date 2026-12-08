<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput } from 'naive-ui'
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/shared/api/client'

import AuthLayout from './AuthLayout.vue'
import { useSession } from './session'

const session = useSession()
const router = useRouter()
const route = useRoute()

const form = reactive({ email: '', password: '' })
const submitting = ref(false)
const error = ref('')

async function submit() {
  submitting.value = true
  error.value = ''
  try {
    await session.login(form.email, form.password)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.replace(redirect)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '登录失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthLayout title="登录" subtitle="使用工作区账号进入 ThingPrism">
    <NForm @submit.prevent="submit">
      <NFormItem label="邮箱">
        <NInput
          v-model:value="form.email"
          placeholder="you@example.com"
          :input-props="{ name: 'email', autocomplete: 'username' }"
        />
      </NFormItem>
      <NFormItem label="密码">
        <NInput
          v-model:value="form.password"
          type="password"
          show-password-on="click"
          placeholder="输入密码"
          :input-props="{ name: 'password', autocomplete: 'current-password' }"
        />
      </NFormItem>
      <NAlert v-if="error" type="error" :show-icon="false" style="margin-bottom: 20px">{{ error }}</NAlert>
      <NButton type="primary" size="large" block attr-type="submit" :loading="submitting">登录</NButton>
    </NForm>
  </AuthLayout>
</template>
