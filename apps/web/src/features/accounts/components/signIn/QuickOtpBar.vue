<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccounts, type Account } from '../../api'
import OtpBox from '../OtpBox.vue'

/**
 * Quick 2FA helper shown during sign-in: displays the current account's TOTP directly when available, or
 * offers a collapsible picker for any saved 2FA account so users never have to leave the OAuth sheet.
 */
const props = defineProps<{ account: Account | null }>()
const accounts = useAccounts()

const expanded = ref(false)
const pickedId = ref('')

const otpAccounts = computed(() => (accounts.data.value ?? []).filter((a) => a.has_otp))
const activeAccount = computed<Account | null>(() => {
  if (props.account?.has_otp) return props.account
  if (!expanded.value || !otpAccounts.value.length) return null
  return otpAccounts.value.find((a) => a.id === pickedId.value) ?? otpAccounts.value[0] ?? null
})

watch(
  otpAccounts,
  (list) => {
    if (!list.some((a) => a.id === pickedId.value)) pickedId.value = list[0]?.id ?? ''
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="account?.has_otp" class="otp-wrap">
    <p class="tp-sub middle">{{ t('signIn.code') }}</p>
    <OtpBox :account="account" />
  </div>
  <div v-else-if="otpAccounts.length" class="otp-wrap">
    <p class="middle">
      <UiButton kind="link" icon="clock" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ t('signIn.quickOtp') }}
      </UiButton>
    </p>
    <div v-if="expanded && activeAccount" class="picker">
      <SelectField
        v-if="otpAccounts.length > 1"
        v-model="pickedId"
        :label="t('signIn.quickOtpAccount')"
        :options="otpAccounts.map((a) => ({ value: a.id, label: a.name, hint: a.email ?? undefined }))"
      />
      <OtpBox :account="activeAccount" />
    </div>
  </div>
</template>

<style scoped>
.otp-wrap {
  margin-top: 14px;
}

.middle {
  text-align: center;
}

.picker {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}
</style>
