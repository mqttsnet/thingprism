<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

/** Whether this folder has an account of its own, and whether it shall have the one that is chosen. */
defineProps<{
  /** Name of the account or pool it was opened with until now; empty: none. */
  usual: string
  /** That one is chosen. */
  same: boolean
}>()
const remember = defineModel<boolean>({ required: true })
const emit = defineEmits<{ forget: []; back: [] }>()
</script>

<template>
  <div class="memory tp-sub" role="status">
    <template v-if="usual && same">
      <Icon name="check" :size="15" />
      <span>{{ t('windows.memory.always') }}</span>
      <UiButton kind="link" @click="emit('forget')">{{ t('windows.memory.forget') }}</UiButton>
    </template>
    <template v-else-if="usual">
      <span class="tp-warn">{{ t('windows.memory.usual', { name: usual }) }}</span>
      <UiButton kind="link" @click="emit('back')">{{ t('windows.memory.back') }}</UiButton>
    </template>
    <template v-else>
      <span>{{ t('windows.memory.keep') }}</span>
      <UiSwitch v-model="remember" :label="t('windows.memory.keep')" />
    </template>
  </div>
</template>

<style scoped>
.memory {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 32px;
  margin-top: 6px;
}

.memory > span {
  flex: 1;
}
</style>
