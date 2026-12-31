<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { listText, t } from '@/shared/i18n/text'
import { systemNotifications } from '@/shared/native/notifications'
import { currentShell } from '@/shared/native/platform'
import AsyncState from '@/shared/ui/AsyncState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { savePreferences, usePreferences, type Category, type CategoryPreference, type NotificationPreferences, type PreferencesUpdate } from '../api'
import ForwardList from '../components/ForwardList.vue'
import KindRows from '../components/KindRows.vue'
import SystemPermission from '../components/SystemPermission.vue'
import { useDeviceNotifications } from '../device'
import { useSamples } from '../samples'

/** 通知: whether the system lets us, what pops up and with a sound, and how little it should disturb. */
const workspaceId = useWorkspaceId()
const client = useQueryClient()
const preferences = usePreferences(workspaceId)
const device = useDeviceNotifications()
const { providers } = useVendors()

/** What happens to windows, accounts and proxies; everything else is about the team and the server. */
const DAILY: readonly Category[] = ['waiting', 'finished', 'quota_low', 'quota_back', 'account_switched', 'sign_in_needed', 'proxy_problem', 'computer_lost']

/** Not every official tool says what it is doing: name those that do. */
function hintOf(kind: CategoryPreference): string {
  const about = t(`notifications.categories.${kind.key}.description`)
  if (kind.key !== 'waiting' && kind.key !== 'finished') return about
  const tools = providers.value.filter((p) => p.supports.includes(kind.key)).map((p) => p.name)
  return tools.length ? t('notifications.settings.onlyFrom', { about, tools: listText(tools) }) : about
}
const kinds = computed(() => (preferences.data.value?.categories ?? []).map((kind) => ({ ...kind, hint: hintOf(kind) })))
const daily = computed(() => DAILY.flatMap((key) => kinds.value.filter((kind) => kind.key === key)))
const others = computed(() => kinds.value.filter((kind) => !DAILY.includes(kind.key)))
const mail = computed(() => preferences.data.value?.mail_enabled ?? false)

const key = () => ['notification-preferences', workspaceId.value]

/** The switch moves at once and goes back when the server did not take it. */
async function save(change: PreferencesUpdate) {
  await client.cancelQueries({ queryKey: key() })
  const before = client.getQueryData<NotificationPreferences>(key())
  if (before) {
    const { categories = [], ...rest } = change
    client.setQueryData<NotificationPreferences>(key(), {
      ...before,
      ...(rest as Partial<NotificationPreferences>),
      categories: before.categories.map((c) => ({ ...c, ...(categories.find((n) => n.key === c.key) as Partial<CategoryPreference> | undefined) })),
    })
  }
  const saved = await attempt(savePreferences(workspaceId.value, change), t('notifications.settings.notSaved'))
  client.setQueryData(key(), saved?.value ?? before)
}

const choose = (kind: Category, way: 'banner' | 'sound' | 'email', on: boolean) => save({ categories: [{ key: kind, [way]: on }] })
const places = computed(() => [
  { value: 'one', label: t('notifications.settings.onInUse') },
  { value: 'all', label: t('notifications.settings.onAll') },
])

/** How one of a kind looks when it pops up, with invented names and nothing behind its buttons. */
const { show: showSample } = useSamples()
const look = (key: Category) => showSample(key, kinds.value.find((kind) => kind.key === key)?.sound ?? false)

const canTry = computed(() => device.support === 'supported' && device.permission !== 'refused' && currentShell() !== 'mobile')

async function tryOne() {
  if ((await device.check()) === 'default') await device.request()
  const sent = await systemNotifications.show({
    id: 'test',
    title: t('notifications.settings.testTitle'),
    body: t('notifications.settings.testBody'),
    sound: true,
    link: '/w/-/settings/notifications',
  })
  if (sent) toastDone(t('notifications.settings.testSent'))
  else toastError(t('notifications.settings.testFailed'))
}
</script>

<template>
  <PageHead :title="t('notifications.title')" :description="t('notifications.settings.lookHint')">
    <UiButton v-if="canTry" icon="bell" data-testid="notifications-test" @click="tryOne">{{ t('notifications.settings.test') }}</UiButton>
  </PageHead>
  <div class="tp-scroll">
    <div class="page">
      <SystemPermission />
      <AsyncState :query="preferences" :what="t('notifications.settings.what')">
        <KindRows :kinds="daily" :mail="mail" @change="choose" @look="look" />

        <h2 class="tp-heading">{{ t('notifications.settings.quiet') }}</h2>
        <SettingRow :title="t('notifications.settings.inFront')" :description="t('notifications.settings.inFrontHint')" icon="eye">
          <UiSwitch
            :model-value="preferences.data.value!.quiet_in_front"
            :label="t('notifications.settings.inFront')"
            @update:model-value="(on) => save({ quiet_in_front: on })"
          />
        </SettingRow>
        <SettingRow :title="t('notifications.settings.focus')" :description="t('notifications.settings.focusHint')" icon="moon" />
        <SettingRow :title="t('notifications.settings.where')" icon="pc">
          <Segmented
            :model-value="preferences.data.value!.everywhere ? 'all' : 'one'"
            :options="places"
            :label="t('notifications.settings.where')"
            @update:model-value="(value) => save({ everywhere: value === 'all' })"
          />
        </SettingRow>

        <h2 class="tp-heading">{{ t('notifications.forward.heading') }}</h2>
        <ForwardList :workspace-id="workspaceId" :kinds="kinds.map((kind) => kind.key)" />

        <template v-if="others.length">
          <h2 class="tp-heading">{{ t('notifications.settings.others') }}</h2>
          <KindRows :kinds="others" :mail="mail" @change="choose" @look="look" />
        </template>
      </AsyncState>
    </div>
  </div>
</template>

<style scoped>
.page {
  max-width: 760px;
  padding: 8px 6px 24px 0;
}

h2 {
  margin: 24px 0 4px;
}
</style>
