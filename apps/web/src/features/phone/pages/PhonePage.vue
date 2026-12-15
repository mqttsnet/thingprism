<script setup lang="ts">
import { IconCopy, IconDeviceMobile, IconQrcode, IconRefresh } from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NInputNumber,
  NPopconfirm,
  NQrCode,
  NRadio,
  NRadioGroup,
  NSpace,
  NSwitch,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { errorText } from '@/shared/api/client'
import { copyText } from '@/shared/lib/clipboard'
import { formatTime } from '@/shared/lib/format'
import { describeUserAgent } from '@/shared/lib/userAgent'

import {
  createPairingCode,
  setPhoneAccess,
  signOutDevice,
  useDevices,
  usePhoneInfo,
  useRefreshPhone,
  type PairingCode,
  type PhoneAddress,
} from '../api'
import { countdown, pairingLink, secondsLeft } from '../pairing'

/**
 * 设置 → 个人 → 手机 App: show a one-time QR code that connects the phone app to this server and
 * signs it in as you, list the phones paired that way, and (super admins, desktop and source
 * installs) open or close the port phones connect to.
 */
const { t } = useI18n()
const message = useMessage()
const info = usePhoneInfo()
const devices = useDevices()
const refresh = useRefreshPhone()

const addresses = computed<PhoneAddress[]>(() => info.data.value?.addresses ?? [])
const chosen = ref<string | null>(null)
watch(
  addresses,
  (list) => {
    if (!list.some((a) => a.url === chosen.value)) chosen.value = list[0]?.url ?? null
  },
  { immediate: true },
)

const code = ref<PairingCode | null>(null)
const left = ref(0)
const creating = ref(false)
let timer: number | undefined

function tick() {
  left.value = code.value ? secondsLeft(code.value.expires_at) : 0
}

async function create() {
  creating.value = true
  try {
    code.value = await createPairingCode()
    tick()
    window.clearInterval(timer)
    timer = window.setInterval(tick, 1000)
  } catch (error) {
    message.error(errorText(error, t('phoneApp.pair.failed')))
  } finally {
    creating.value = false
  }
}

onBeforeUnmount(() => window.clearInterval(timer))
// A code is for the address it was shown with: another address needs a new code.
watch(chosen, () => (code.value = null))

const link = computed(() => (code.value && chosen.value ? pairingLink(chosen.value, code.value.code) : ''))
const expired = computed(() => !!code.value && left.value === 0)

// A paired phone signing in makes the code used: show the new device.
watch(expired, (now) => {
  if (now) void refresh()
})
watch(
  () => devices.data.value?.filter((d) => d.method === 'pairing').length,
  (count, before) => {
    if (code.value && before !== undefined && count !== undefined && count > before) code.value = null
  },
)

async function copyValue(text: string) {
  if (await copyText(text)) message.success(t('phoneApp.pair.copied'))
  else message.error(t('phoneApp.pair.copyFailed'))
}

// ---------------------------------------------------------------- 允许手机连接

const access = computed(() => info.data.value?.access ?? null)
const manage = computed(() => info.data.value?.manage ?? false)
const port = ref(8736)
const saving = ref(false)
watch(
  access,
  (value) => {
    if (value) port.value = value.port
  },
  { immediate: true },
)

async function save(enabled: boolean) {
  saving.value = true
  try {
    await setPhoneAccess(enabled, port.value)
    message.success(t('phoneApp.access.saved'))
  } catch (error) {
    message.error(errorText(error, t('phoneApp.access.reasons.start_failed')))
  } finally {
    saving.value = false
    await refresh()
  }
}

const warning = computed(() => {
  const w = info.data.value?.warning
  if (w === 'loopback') return t('phoneApp.warning.loopback')
  if (w === 'phone_access_off') return manage.value ? t('phoneApp.warning.accessOff') : t('phoneApp.warning.accessOffMember')
  return ''
})

// ---------------------------------------------------------------- paired phones

const paired = computed(() => (devices.data.value ?? []).filter((d) => d.method === 'pairing'))

async function signOut(id: string) {
  try {
    await signOutDevice(id)
    message.success(t('phoneApp.devices.signedOut'))
  } catch (error) {
    message.error(errorText(error, t('phoneApp.devices.signOutFailed')))
  } finally {
    await refresh()
  }
}
</script>

<template>
  <div class="phone-page">
    <NCard :title="t('phoneApp.pair.title')">
      <p class="intro">{{ t('phoneApp.pair.intro') }}</p>
      <NAlert v-if="warning" type="warning" :show-icon="false" class="block">{{ warning }}</NAlert>

      <template v-if="addresses.length">
        <h3 class="label">{{ t('phoneApp.pair.address') }}</h3>
        <NRadioGroup v-model:value="chosen" class="addresses" data-testid="phone-addresses">
          <NRadio v-for="a in addresses" :key="a.url" :value="a.url" class="address">
            <span class="url">{{ a.url }}</span>
            <NTag size="small" :bordered="false" :type="a.kind === 'public' ? 'success' : a.kind === 'tailscale' ? 'info' : 'default'">
              {{ t(`phoneApp.kinds.${a.kind}`) }}
            </NTag>
            <span v-if="a.interface" class="tp-muted interface">{{ a.interface }}</span>
          </NRadio>
        </NRadioGroup>
        <p class="tp-muted hint">{{ t('phoneApp.pair.addressHint') }}</p>

        <div v-if="code && link" class="qr-row">
          <div class="qr" :class="{ faded: expired }">
            <NQrCode :value="link" :size="200" :padding="10" error-correction-level="M" data-testid="pairing-qr" />
          </div>
          <div class="qr-text">
            <p :class="expired ? 'expired' : 'tp-muted'">
              {{ expired ? t('phoneApp.pair.expired') : t('phoneApp.pair.expires', { time: countdown(left) }) }}
            </p>
            <h3 class="label">{{ t('phoneApp.pair.link') }}</h3>
            <code class="link" data-testid="pairing-link">{{ link }}</code>
            <NSpace>
              <NButton size="small" @click="copyValue(link)">
                <template #icon><IconCopy :size="16" /></template>
                {{ t('phoneApp.pair.copy') }}
              </NButton>
              <NButton size="small" :loading="creating" @click="create">
                <template #icon><IconRefresh :size="16" /></template>
                {{ t('phoneApp.pair.again') }}
              </NButton>
            </NSpace>
            <p class="tp-muted hint">{{ t('phoneApp.pair.linkHint') }}</p>
          </div>
        </div>
        <NButton v-else type="primary" :loading="creating" :disabled="!chosen" data-testid="pairing-create" @click="create">
          <template #icon><IconQrcode :size="18" /></template>
          {{ t('phoneApp.pair.create') }}
        </NButton>
      </template>
      <p class="tp-muted hint">{{ t('phoneApp.pair.download') }}</p>
    </NCard>

    <NCard v-if="access" :title="t('phoneApp.access.title')">
      <p class="intro">{{ t('phoneApp.access.intro') }}</p>
      <div class="access-row">
        <NSwitch
          :value="access.enabled"
          :loading="saving"
          :disabled="!manage"
          data-testid="phone-access-switch"
          @update:value="save"
        />
        <span class="port-label">{{ t('phoneApp.access.port') }}</span>
        <NInputNumber v-model:value="port" :min="1024" :max="65535" :show-button="false" :disabled="!manage" style="width: 110px" />
        <NButton v-if="manage && access.enabled && port !== access.port" size="small" :loading="saving" @click="save(true)">
          {{ t('phoneApp.access.save') }}
        </NButton>
      </div>
      <p class="status">
        <NTag v-if="access.running" type="success" :bordered="false">{{ t('phoneApp.access.running', { port: access.port }) }}</NTag>
        <NTag v-else-if="access.enabled && access.error" type="error" :bordered="false">
          {{ t('phoneApp.access.error', { port: access.port, reason: t(`phoneApp.access.reasons.${access.error}`) }) }}
        </NTag>
        <NTag v-else :bordered="false">{{ t('phoneApp.access.off') }}</NTag>
        <span v-if="!manage" class="tp-muted">{{ t('phoneApp.access.readOnly') }}</span>
      </p>
      <ul class="notes tp-muted">
        <li>{{ t('phoneApp.access.notes.trusted') }}</li>
        <li>{{ t('phoneApp.access.notes.tailscale') }}</li>
        <li>{{ t('phoneApp.access.notes.internet') }}</li>
      </ul>
    </NCard>

    <NCard :title="t('phoneApp.devices.title')">
      <NEmpty v-if="!paired.length" :description="t('phoneApp.devices.empty')" />
      <ul v-else class="devices">
        <li v-for="device in paired" :key="device.id" class="device">
          <IconDeviceMobile :size="22" class="device-icon" />
          <div class="device-text">
            <strong>{{ describeUserAgent(device.user_agent) }}</strong>
            <span class="tp-muted">
              {{ t('phoneApp.devices.paired', { time: formatTime(device.created_at) }) }}
              <template v-if="device.last_seen_at"> · {{ t('phoneApp.devices.seen', { time: formatTime(device.last_seen_at) }) }}</template>
              <template v-if="device.ip"> · {{ device.ip }}</template>
            </span>
          </div>
          <NPopconfirm @positive-click="signOut(device.id)">
            <template #trigger>
              <NButton size="small" secondary type="error">{{ t('phoneApp.devices.signOut') }}</NButton>
            </template>
            {{ t('phoneApp.devices.signOutConfirm') }}
          </NPopconfirm>
        </li>
      </ul>
    </NCard>
  </div>
</template>

<style scoped>
.phone-page {
  display: grid;
  gap: 16px;
  max-width: 880px;
}

.intro {
  margin: 0 0 12px;
  line-height: 1.6;
}

.block {
  margin-bottom: 12px;
}

.label {
  margin: 12px 0 6px;
  font-size: 14px;
  font-weight: 600;
}

.addresses {
  display: grid;
  gap: 6px;
}

.address :deep(.n-radio__label) {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.url {
  font-family: var(--tp-font-mono, ui-monospace, monospace);
}

.interface,
.hint {
  font-size: 13px;
}

.hint {
  margin: 8px 0 12px;
}

.qr-row {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  align-items: flex-start;
}

.qr {
  line-height: 0;
}

.qr.faded {
  opacity: 0.25;
}

.qr-text {
  flex: 1;
  min-width: 240px;
}

.expired {
  color: var(--tp-error);
}

.link {
  display: block;
  margin-bottom: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--tp-page);
  font-size: 12px;
  word-break: break-all;
}

.access-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.port-label {
  margin-left: 8px;
}

.status {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.notes {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.7;
}

.devices {
  margin: 0;
  padding: 0;
  list-style: none;
}

.device {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--tp-border);
}

.device:last-child {
  border-bottom: 0;
}

.device-icon {
  color: var(--tp-text-muted);
}

.device-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 13px;
}

.device-text strong {
  font-size: 14px;
}
</style>
