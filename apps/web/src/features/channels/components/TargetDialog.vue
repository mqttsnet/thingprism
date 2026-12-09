<script setup lang="ts">
import { NButton, NEmpty, NModal, NRadio, NRadioGroup, useMessage } from 'naive-ui'
import { ref, watch } from 'vue'

import { errorText } from '@/shared/api/client'

import { chooseTarget, type ChannelInfo } from '../api'

/** Where an authorized account's posts go when the platform has several (Facebook pages, Pinterest boards). */
const props = defineProps<{ workspaceId: string; account: { id: string; name: string } | null; channel: ChannelInfo | null }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const message = useMessage()

const picked = ref<string | null>(null)
const saving = ref(false)
watch(
  () => props.account,
  () => (picked.value = props.channel?.connection?.target_id ?? null),
  { immediate: true },
)

async function save() {
  if (!props.account || !picked.value) return
  saving.value = true
  try {
    await chooseTarget(props.workspaceId, props.account.id, picked.value)
    message.success('已保存，之后的发布都发到这里')
    emit('saved')
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NModal
    :show="!!account"
    preset="card"
    :title="`「${account?.name ?? ''}」发布到哪个${channel?.targets ?? ''}`"
    style="width: min(440px, 94vw)"
    @update:show="!$event && emit('close')"
  >
    <NEmpty v-if="!channel?.connection?.targets.length" :description="`授权的账号没有可以发布的${channel?.targets ?? ''}`" />
    <NRadioGroup v-else v-model:value="picked" class="targets" data-testid="connect-targets">
      <NRadio v-for="t in channel.connection.targets" :key="t.id" :value="t.id" :label="t.name" />
    </NRadioGroup>
    <div class="actions">
      <NButton @click="emit('close')">取消</NButton>
      <NButton type="primary" :disabled="!picked" :loading="saving" data-testid="connect-target-save" @click="save">保存</NButton>
    </div>
  </NModal>
</template>

<style scoped>
.targets {
  display: grid;
  gap: 10px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
</style>
