<script setup lang="ts">
import { NAlert, NButton, NForm, NFormItem, NInput, NModal, useMessage } from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { errorText } from '@/shared/api/client'

import { connectWithPassword } from '../api'

/**
 * Connect an account that signs in with an app password (Bluesky). The password goes to the
 * server once, which exchanges it for tokens and keeps only those, sealed.
 */
const props = defineProps<{ workspaceId: string; account: { id: string; name: string } | null; platformName: string; consoleUrl: string }>()
const emit = defineEmits<{ close: []; connected: [] }>()
const message = useMessage()

const form = reactive({ identifier: '', password: '' })
const saving = ref(false)
const valid = computed(() => form.identifier.trim() && form.password.trim())

watch(
  () => props.account,
  () => {
    form.identifier = ''
    form.password = ''
  },
)

async function connect() {
  if (!props.account) return
  saving.value = true
  try {
    await connectWithPassword(props.workspaceId, props.account.id, { identifier: form.identifier.trim(), password: form.password.trim() })
    message.success(`「${props.account.name}」已连接，可以发布了`)
    emit('connected')
  } catch (error) {
    message.error(errorText(error, '连接失败，请检查账号和应用密码'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NModal
    :show="!!account"
    preset="card"
    :title="`连接 ${platformName} 账号`"
    style="width: min(480px, 94vw)"
    @update:show="!$event && emit('close')"
  >
    <NAlert type="info" :show-icon="false" class="notice">
      请使用<strong>应用密码</strong>，不要填登录密码：在 {{ platformName }} 的
      <a :href="consoleUrl" target="_blank" rel="noopener noreferrer">设置 → 隐私与安全 → 应用密码</a>
      里新建一个。ThingPrism 只用它换取授权，不保存密码；随时可以在那里撤销。
    </NAlert>
    <NForm label-placement="top" @submit.prevent="connect">
      <NFormItem label="账号（handle 或邮箱）" required>
        <NInput v-model:value="form.identifier" placeholder="例如 sakura.bsky.social" maxlength="253" data-testid="connect-identifier" />
      </NFormItem>
      <NFormItem label="应用密码" required>
        <NInput
          v-model:value="form.password"
          type="password"
          show-password-on="click"
          placeholder="xxxx-xxxx-xxxx-xxxx"
          maxlength="200"
          :input-props="{ autocomplete: 'off' }"
          data-testid="connect-password"
        />
      </NFormItem>
      <div class="actions">
        <NButton @click="emit('close')">取消</NButton>
        <NButton type="primary" attr-type="submit" :disabled="!valid" :loading="saving" data-testid="connect-save">连接</NButton>
      </div>
    </NForm>
  </NModal>
</template>

<style scoped>
.notice {
  margin-bottom: 16px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
