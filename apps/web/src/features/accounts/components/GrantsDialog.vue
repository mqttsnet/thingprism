<script setup lang="ts">
import { NButton, NCheckbox, NCheckboxGroup, NEmpty, NModal, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { atLeast, ROLE_LABELS, type Role } from '@/app/navigation'
import { useMembers } from '@/features/members/api'
import { errorText } from '@/shared/api/client'

import { setGrants, type Account } from '../api'

/** Which operators may publish, log in and take over with the account. Admins always may. */
const props = defineProps<{ workspaceId: string; account: Account | null }>()
const emit = defineEmits<{ close: []; saved: [Account] }>()
const message = useMessage()

const show = computed(() => !!props.account)
const members = useMembers(() => props.workspaceId)
const chosen = ref<string[]>([])
const saving = ref(false)

watch(
  () => props.account,
  (a) => {
    chosen.value = [...(a?.grants ?? [])]
  },
  { immediate: true },
)

const operators = computed(() => (members.data.value ?? []).filter((m) => m.role === 'operator'))
const admins = computed(() => (members.data.value ?? []).filter((m) => atLeast(m.role, 'admin')))

async function save() {
  if (!props.account) return
  saving.value = true
  try {
    emit('saved', await setGrants(props.workspaceId, props.account.id, chosen.value))
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NModal :show="show" preset="card" :title="`可以使用「${account?.name ?? ''}」的成员`" style="width: min(480px, 94vw)" @update:show="!$event && emit('close')">
    <p class="tp-muted lead">选中的运营可以用这个账号发布、登录和接管浏览器。编辑和只读成员不能使用账号。</p>
    <NEmpty v-if="!operators.length" size="small" description="工作区里还没有运营成员。可以在「设置 · 成员」里邀请。" />
    <NCheckboxGroup v-else v-model:value="chosen">
      <div class="list">
        <NCheckbox v-for="m in operators" :key="m.user_id" :value="m.user_id" :label="`${m.display_name}（${m.email}）`" />
      </div>
    </NCheckboxGroup>
    <p v-if="admins.length" class="tp-muted admins">
      始终可以使用：{{ admins.map((m) => `${m.display_name}（${ROLE_LABELS[m.role as Role]}）`).join('、') }}
    </p>
    <div class="actions">
      <NButton @click="emit('close')">取消</NButton>
      <NButton type="primary" :loading="saving" :disabled="!operators.length" @click="save">保存</NButton>
    </div>
  </NModal>
</template>

<style scoped>

.lead,
.admins {
  margin: 0 0 12px;
  font-size: 13px;
}

.admins {
  margin-top: 12px;
}

.list {
  display: grid;
  gap: 8px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
</style>
