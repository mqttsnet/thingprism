<script setup lang="ts">
import { IconDeviceDesktop, IconDeviceMobile } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NButton, NCard, NSwitch, NTag, useMessage } from 'naive-ui'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { systemNotifications } from '@/shared/native/notifications'
import { currentShell, operatingSystem } from '@/shared/native/platform'

import { savePreferences, savePushPreferences, usePreferences, type Category } from '../api'
import { useDeviceNotifications } from '../device'
import { categoryText } from '../texts'

/**
 * What this member hears about, and how: every notification lands in the inbox; per category they
 * choose whether it pops up (a message in the page, a system notification in the background) and
 * whether it is mailed. System notifications are switched on per device.
 */
const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const { t, te } = useI18n()
const queryClient = useQueryClient()
const prefs = usePreferences(workspaceId)
const device = useDeviceNotifications()
const saving = ref<string | null>(null)

const desktop = currentShell() === 'desktop'
const mobile = currentShell() === 'mobile'
const os = operatingSystem()
const origin = globalThis.location?.origin ?? ''
/** Where this system keeps its notification settings, for "change it in …". */
const systemSettings = computed(() => t(`notifications.device.places.${os}`))
const categories = computed(() =>
  (prefs.data.value?.categories ?? []).map((c) => ({ ...c, ...categoryText({ t, te }, c) })),
)

onMounted(() => device.check())

const deviceState = computed(() => {
  if (device.support === 'unsupported') return 'unsupported'
  if (device.support === 'insecure') return 'insecure'
  if (device.permission === 'denied') return 'denied'
  if (device.permission === 'default') return 'ask'
  return 'granted'
})

async function allow() {
  const result = await device.request()
  if (result === 'granted') message.success(t('notifications.device.allowed'))
  else if (result === 'denied') message.warning(t('notifications.device.denied'))
  else if (desktop) message.error(t('notifications.device.desktopTooOld'))
}

function test() {
  const shown = systemNotifications.show({
    title: t('notifications.device.testTitle'),
    body: t('notifications.device.testBody'),
    tag: 'thingprism-test',
  })
  if (!shown) message.error(t('notifications.device.testFailed'))
  else if (desktop || os === 'mac') message.info(t('notifications.device.testCheck', { place: systemSettings.value }))
}

async function toggle(key: Category, channel: 'push' | 'email', enabled: boolean) {
  const current = prefs.data.value
  if (!current) return
  const muted = current.categories
    .filter((c) => c.channels.includes(channel))
    .filter((c) => (c.key === key ? !enabled : !c[channel]))
    .map((c) => c.key)
  saving.value = `${key}:${channel}`
  try {
    const saved = channel === 'push' ? await savePushPreferences(workspaceId.value, muted) : await savePreferences(workspaceId.value, muted)
    queryClient.setQueryData(['notification-preferences', workspaceId.value], saved)
  } catch (error) {
    message.error(errorText(error, t('notifications.channels.notSaved')))
  } finally {
    saving.value = null
  }
}
</script>

<template>
  <div class="notifications">
    <NCard :title="t('notifications.device.title')" size="small" data-testid="device-notifications">
      <template #header-extra>
        <NTag size="small" :bordered="false" type="info">
          <template #icon><component :is="mobile ? IconDeviceMobile : IconDeviceDesktop" :size="14" /></template>
          {{ t(`notifications.device.${desktop ? 'desktop' : mobile ? 'mobile' : 'browser'}`) }}
        </NTag>
      </template>
      <p class="tp-muted intro">
        {{ mobile ? t('notifications.device.introMobile') : desktop && os === 'mac' ? t('notifications.device.introMac') : t('notifications.device.intro') }}
      </p>

      <!-- The phone apps say what they do in the intro; the browser advice does not apply to them. -->
      <template v-if="mobile" />
      <NAlert v-else-if="deviceState === 'unsupported'" type="default" :bordered="false">
        {{ t('notifications.device.unsupported') }}
      </NAlert>
      <NAlert v-else-if="deviceState === 'insecure'" type="warning" :bordered="false">
        <i18n-t keypath="notifications.device.insecure" scope="global">
          <template #origin><code>{{ origin }}</code></template>
        </i18n-t>
      </NAlert>
      <NAlert v-else-if="deviceState === 'denied'" type="warning" :bordered="false">
        {{ desktop ? t('notifications.device.deniedDesktop', { place: systemSettings }) : t('notifications.device.deniedBrowser') }}
      </NAlert>
      <div v-else-if="deviceState === 'ask'" class="row">
        <div>
          <strong>{{ t('notifications.device.allow') }}</strong>
          <span class="tp-muted small">{{ desktop ? t('notifications.device.allowDesktop') : t('notifications.device.allowBrowser') }}</span>
        </div>
        <NButton type="primary" data-testid="device-allow" @click="allow">{{ t('notifications.device.allowButton') }}</NButton>
      </div>
      <template v-else>
        <div class="row">
          <div>
            <strong>{{ t('notifications.device.use') }}</strong>
            <span class="tp-muted small">
              {{
                desktop
                  ? t('notifications.device.useHintDesktop', { place: systemSettings })
                  : t('notifications.device.useHintBrowser', { place: t('notifications.device.places.other') })
              }}
            </span>
          </div>
          <NSwitch :value="device.enabled" :aria-label="t('notifications.device.use')" data-testid="device-switch" @update:value="device.setEnabled" />
        </div>
        <div class="row">
          <div>
            <strong>{{ t('notifications.device.test') }}</strong>
            <span class="tp-muted small">{{ t('notifications.device.testHint') }}</span>
          </div>
          <NButton secondary data-testid="device-test" @click="test">{{ t('notifications.device.testButton') }}</NButton>
        </div>
      </template>
    </NCard>

    <NCard :title="t('notifications.channels.title')" size="small" data-testid="notification-preferences">
      <template v-if="prefs.data.value">
        <i18n-t keypath="notifications.channels.intro" tag="p" class="tp-muted intro" scope="global">
          <template #email><strong>{{ prefs.data.value.email }}</strong></template>
        </i18n-t>
        <NAlert v-if="!prefs.data.value.mail_enabled" type="info" :bordered="false" class="alert">
          {{ t('notifications.channels.noMail') }}
          <RouterLink v-if="isAdmin" :to="{ name: 'settings-mail', params: { workspaceId } }">
            {{ t('notifications.channels.setUpMail') }}
          </RouterLink>
          <template v-else>{{ t('notifications.channels.askAdmin') }}</template>
        </NAlert>
        <table class="matrix">
          <thead>
            <tr>
              <th scope="col">{{ t('notifications.channels.category') }}</th>
              <th scope="col">{{ t('notifications.channels.push') }}</th>
              <th scope="col">{{ t('notifications.channels.email') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in categories" :key="c.key" data-testid="notification-category" :data-key="c.key">
              <th scope="row">
                <strong>{{ c.label }}</strong>
                <span class="tp-muted small">{{ c.description }}</span>
              </th>
              <td>
                <NSwitch
                  v-if="c.channels.includes('push')"
                  :value="c.push"
                  :loading="saving === `${c.key}:push`"
                  :aria-label="`${c.label} · ${t('notifications.channels.push')}`"
                  @update:value="(v: boolean) => toggle(c.key, 'push', v)"
                />
                <span v-else class="tp-muted">—</span>
              </td>
              <td>
                <NSwitch
                  v-if="c.channels.includes('email')"
                  :value="c.email"
                  :loading="saving === `${c.key}:email`"
                  :aria-label="`${c.label} · ${t('notifications.channels.email')}`"
                  @update:value="(v: boolean) => toggle(c.key, 'email', v)"
                />
                <span v-else class="tp-muted" :title="t('notifications.channels.noEmail')">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </template>
    </NCard>
  </div>
</template>

<style scoped>
.notifications {
  display: grid;
  gap: 16px;
  max-width: 760px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.alert {
  margin-bottom: 12px;
}

.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 0;
  border-top: 1px solid var(--tp-border);
}

.row div,
.matrix th[scope='row'] {
  display: grid;
  gap: 2px;
}

.small {
  font-size: 12px;
  font-weight: 400;
}

.matrix {
  width: 100%;
  border-collapse: collapse;
}

.matrix th,
.matrix td {
  padding: 10px 8px;
  border-bottom: 1px solid var(--tp-border);
  text-align: left;
}

.matrix thead th {
  font-size: 12px;
  font-weight: 600;
  color: var(--tp-text-muted);
}

.matrix td,
.matrix thead th:not(:first-child) {
  width: 88px;
  text-align: center;
}

.matrix tbody tr:last-child th,
.matrix tbody tr:last-child td {
  border-bottom: 0;
}

code {
  font-size: 12px;
}
</style>
