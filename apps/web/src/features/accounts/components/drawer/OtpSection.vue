<script setup lang="ts">
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { askText, confirm } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi, type Account } from '../../api'
import OtpBox from '../OtpBox.vue'

/** The account's two-step code, where it is needed, or the way to add its secret. */
const props = defineProps<{ account: Account; editable: boolean }>()
const api = useAccountApi()

const SHORTEST = 8
async function add() {
  const secret = await askText({
    title: t('accounts.otp.addTitle'),
    description: t('accounts.otp.addHint', { name: props.account.name }),
    placeholder: t('accounts.otp.placeholder'),
    check: (value) => (value.length < SHORTEST ? t('accounts.otp.tooShort') : null),
  })
  if (secret && (await attempt(api.setOtp(props.account.id, secret), t('common.failed')))) toastDone(t('accounts.otp.added'))
}

/** The secret is gone for good: only the official site can show it again. */
async function remove() {
  const sure = await confirm({
    title: t('accounts.otp.removeTitle'),
    description: t('accounts.otp.removeHint'),
    action: t('common.remove'),
  })
  if (sure && (await attempt(api.removeOtp(props.account.id), t('common.failed')))) toastDone(t('accounts.otp.removed'))
}
</script>

<template>
  <DrawerSection :title="t('accounts.otp.title')">
    <template v-if="editable" #action>
      <UiButton v-if="account.has_otp" kind="link" @click="remove">{{ t('common.remove') }}</UiButton>
      <UiButton v-else kind="link" icon="plus" @click="add">{{ t('accounts.otp.add') }}</UiButton>
    </template>
    <OtpBox v-if="account.has_otp" :key="account.id" :account="account" />
    <p v-else class="tp-sub">{{ t('accounts.otp.hint') }}</p>
  </DrawerSection>
</template>
