<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import SecurityEventList from '@/app/auth/SecurityEventList.vue'
import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { dayText } from '@/shared/lib/time'
import { inDesktopApp } from '@/shared/native/desktop'
import AsyncState from '@/shared/ui/AsyncState.vue'
import { confirm } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Pager from '@/shared/ui/Pager.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { ACTIVITY_PAGE, useActivityLog, useSecurityApi, useSignedIn, useTwoStep } from '../api'
import AppStartSheet from '../components/AppStartSheet.vue'
import DeviceList from '../components/DeviceList.vue'
import PasswordSheet from '../components/PasswordSheet.vue'
import TwoStepSheet, { type TwoStepTask } from '../components/TwoStepSheet.vue'

/** 账户安全: one's own password, second step, devices, and what happened with them lately. */
const FEW_CODES = 3
const route = useRoute()
const api = useSecurityApi()
const twoStep = useTwoStep()
const devices = useSignedIn()
const page = ref(0)
const activity = useActivityLog(page)

const changing = ref(false)
const task = ref<TwoStepTask | null>(null)

const state = computed(() => twoStep.data.value)
const twoStepText = computed(() => {
  if (!state.value?.enabled) return t('account.twoStep.offHint')
  const since = state.value.enabled_at ? t('account.twoStep.since', { day: dayText(state.value.enabled_at) }) : ''
  return [since, t('securityEvent.codesLeft', { count: state.value.recovery_codes_left })].filter(Boolean).join(' · ')
})
const session = useSession()
/** The second step comes after a password: without one there is no first. */
const hasPassword = computed(() => session.user?.has_password !== false)
const others = computed(() => (devices.data.value ?? []).filter((d) => !d.current).length)

const stopping = ref(false)
async function askAtStart(asks: boolean) {
  if (!asks) stopping.value = true
  else if (await attempt(api.askAtStart(true), t('common.failed'))) await session.load()
}

async function signOutOthers() {
  const sure = await confirm({ title: t('account.devices.othersTitle'), description: t('account.devices.othersText', { count: others.value }), action: t('me.signOut') })
  if (sure && (await attempt(api.signOutOthers(), t('common.failed')))) toastDone(t('account.devices.othersEnded'))
}

// 我的账户 leads to a part of this page.
onMounted(() => route.hash && document.querySelector(route.hash)?.scrollIntoView({ block: 'start' }))
</script>

<template>
  <div class="page">
    <SettingRow
      id="password"
      icon="key"
      :title="t(hasPassword ? 'auth.password' : 'account.password.none')"
      :description="t(hasPassword ? 'account.password.about' : 'account.password.noneAbout')"
      data-testid="password-card"
    >
      <UiButton data-testid="change-password" @click="changing = true">{{ t(hasPassword ? 'me.password' : 'account.password.first') }}</UiButton>
    </SettingRow>
    <SettingRow v-if="hasPassword && inDesktopApp()" icon="lock" :title="t('account.appStart.title')" :description="t('account.appStart.about')">
      <UiSwitch :model-value="session.user?.app_asks ?? true" :label="t('account.appStart.title')" @update:model-value="askAtStart" />
    </SettingRow>
    <SettingRow v-if="hasPassword" id="two-step" icon="lock" :title="t(state?.enabled ? 'account.twoStep.on' : 'account.twoStep.off')" data-testid="mfa-card">
      <template #description>
        {{ twoStepText }}
        <span v-if="state?.enabled && state.recovery_codes_left <= FEW_CODES" class="tp-warn">{{ t('account.codes.few') }}</span>
      </template>
      <template v-if="state?.enabled">
        <UiButton @click="task = 'codes'">{{ t('account.twoStep.title.codes') }}</UiButton>
        <UiButton @click="task = 'disable'">{{ t('account.twoStep.turnOff') }}</UiButton>
      </template>
      <UiButton v-else-if="state" kind="primary" @click="task = 'enable'">{{ t('account.twoStep.turnOn') }}</UiButton>
    </SettingRow>

    <DrawerSection id="devices" :level="2" :title="t('me.sessions')" data-testid="devices-card">
      <template #action><UiButton v-if="others" kind="link" @click="signOutOthers">{{ t('account.devices.others') }}</UiButton></template>
      <DeviceList />
    </DrawerSection>

    <DrawerSection id="activity" :level="2" :title="t('account.activity.title')" data-testid="activity-card">
      <p class="tp-sub">{{ t('account.activity.hint') }}</p>
      <AsyncState :query="activity" :what="t('account.activity.title')">
        <SecurityEventList :events="activity.data.value?.items ?? []" />
        <Pager v-model="page" :total="activity.data.value?.total ?? 0" :size="ACTIVITY_PAGE" />
      </AsyncState>
    </DrawerSection>
  </div>
  <PasswordSheet v-model:open="changing" />
  <AppStartSheet v-model:open="stopping" />
  <TwoStepSheet v-model:task="task" />
</template>

<style scoped>
.page {
  max-width: 760px;
}

.page > :deep(section) {
  margin-top: 28px;
}
</style>
