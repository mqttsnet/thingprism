<script setup lang="ts">
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import PasswordField from '@/features/transfer/components/PasswordField.vue'
import { t } from '@/shared/i18n/text'
import UiButton from '@/shared/ui/UiButton.vue'

import PasswordSheet from './PasswordSheet.vue'

/**
 * One's own password, before something that only the person themselves may do. The owner of a desktop
 * installation may have none yet: an app that was left open would be enough then, so they choose one first.
 */
defineProps<{ label: string; hint?: string; error?: string | null }>()
const password = defineModel<string>({ required: true })
const session = useSession()
const has = computed(() => session.user?.has_password !== false)
const choosing = ref(false)
</script>

<template>
  <PasswordField v-if="has" v-model="password" :label="label" :hint="hint" :error="error" />
  <div v-else class="none" data-testid="no-password">
    <span>
      <b>{{ t('account.password.needed') }}</b>
      <span class="tp-sub">{{ t('account.password.neededHint') }}</span>
    </span>
    <UiButton @click="choosing = true">{{ t('account.password.first') }}</UiButton>
    <PasswordSheet v-model:open="choosing" />
  </div>
</template>

<style scoped>
.none {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.none > span {
  display: grid;
  flex: 1;
  gap: 3px;
}

b {
  font-weight: 600;
}
</style>
