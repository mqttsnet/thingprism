<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useAccountRights } from '@/features/accounts/useAccountRights'
import { useVendors, vendorName, type VendorInfo } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { useGateway, useGatewayApps } from '@/features/gateway/api'
import { useProxies } from '@/features/proxies/api'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import PrismGlass from './PrismGlass.vue'

/** Zero-account launchpad: fast onboarding actions, quick vendor shortcuts, and live workspace readiness. */
const emit = defineEmits<{ import: [] }>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const { has } = useWorkspace()
const { manages, uses } = useAccountRights()
const signIn = useSignInFlow()
const { vendors } = useVendors()
const proxies = useProxies()
const devices = useDevices()
const hasGateway = computed(() => has('gateway'))
const gateway = useGateway(hasGateway)
const gatewayApps = useGatewayApps(30_000, hasGateway)

const canChat = computed(() => router.hasRoute('chat'))
const featuredVendors = computed(() => vendors.value.filter((v) => !v.added).slice(0, 10))
const totalVendors = computed(() => vendors.value.length)

const proxyTotal = computed(() => proxies.data.value?.length ?? 0)
const proxyOk = computed(() => (proxies.data.value ?? []).filter((p) => p.state === 'ok').length)
const onlineDevices = computed(() => (devices.data.value ?? []).filter((d) => d.online).length)
const detectedTools = computed(
  () => new Set((devices.data.value ?? []).flatMap((d) => (d.tools ?? []).filter((tool) => Boolean(tool.path)).map((tool) => tool.provider))).size,
)

const page = (name: string) => ({ name, params: { workspaceId: workspaceId.value } })

function capabilityTags(v: VendorInfo): string {
  return [
    v.work ? t('overview.cap.work') : null,
    v.chat ? t('overview.cap.chat') : null,
    v.gateway ? t('overview.cap.gateway') : null,
  ]
    .filter(Boolean)
    .join(' · ')
}
</script>

<template>
  <div class="tp-scroll start">
    <section class="hero">
      <div class="hero-mark" aria-hidden="true">
        <i class="hero-glow" />
        <PrismGlass class="hero-prism" />
      </div>
      <div class="hero-body">
        <h1>{{ t('overview.heroTitle') }}</h1>
        <p class="tp-sub hint">{{ t('overview.heroHint') }}</p>
        <div v-if="uses" class="actions">
          <UiButton kind="primary" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('overview.addAccount') }}</UiButton>
          <UiButton v-if="manages" icon="radar" @click="emit('import')">{{ t('overview.importOrScan') }}</UiButton>
          <UiButton v-if="canChat" icon="chat" @click="signIn.open({ kind: 'add', use: 'chat' })">{{ t('overview.addChatAccount') }}</UiButton>
        </div>
      </div>
    </section>

    <section v-if="uses && featuredVendors.length" class="vendors">
      <div class="section-head">
        <h2>{{ t('overview.quickVendors') }}</h2>
        <button v-if="totalVendors > featuredVendors.length" type="button" class="link-btn tp-sub" @click="signIn.open({ kind: 'add' })">
          {{ t('overview.allVendors', { count: totalVendors }) }}
        </button>
      </div>
      <div class="vendor-grid">
        <button
          v-for="v in featuredVendors"
          :key="v.id"
          type="button"
          class="vendor-card"
          @click="signIn.open({ kind: 'add', vendorId: v.id })"
        >
          <Tile :icon="v.icon" />
          <span class="vendor-text">
            <b class="tp-strong tp-ellipsis">{{ vendorName(v) }}</b>
            <span class="tp-sub">{{ capabilityTags(v) }}</span>
          </span>
          <Icon name="plus" :size="15" class="vendor-plus" />
        </button>
      </div>
    </section>

    <section class="readiness">
      <RouterLink :to="page('proxies')" class="ready-card">
        <Tile icon="globe" />
        <span class="ready-text">
          <b class="tp-strong">{{ t('overview.readiness.proxiesTitle') }}</b>
          <span class="tp-sub">
            {{
              proxyTotal > 0
                ? t('overview.readiness.proxiesReady', { ok: proxyOk, total: proxyTotal })
                : t('overview.readiness.proxiesEmpty')
            }}
          </span>
        </span>
        <Icon name="next" :size="15" class="arrow" />
      </RouterLink>

      <RouterLink :to="page('pools')" class="ready-card">
        <Tile icon="pool" />
        <span class="ready-text">
          <b class="tp-strong">{{ t('overview.readiness.poolsTitle') }}</b>
          <span class="tp-sub">{{ t('overview.readiness.poolsHint') }}</span>
        </span>
        <Icon name="next" :size="15" class="arrow" />
      </RouterLink>

      <RouterLink v-if="hasGateway && router.hasRoute('gateway')" :to="page('gateway')" class="ready-card">
        <Tile icon="gate" />
        <span class="ready-text">
          <b class="tp-strong">{{ t('overview.readiness.gatewayTitle') }}</b>
          <span class="tp-sub">
            {{
              gateway.data.value?.enabled
                ? t('overview.readiness.gatewayReady', { apps: gatewayApps.data.value?.length ?? 0 })
                : t('overview.readiness.gatewayOff')
            }}
          </span>
        </span>
        <Icon name="next" :size="15" class="arrow" />
      </RouterLink>

      <RouterLink :to="page('devices')" class="ready-card">
        <Tile icon="laptop" />
        <span class="ready-text">
          <b class="tp-strong">{{ t('overview.readiness.devicesTitle') }}</b>
          <span class="tp-sub">
            {{
              onlineDevices > 0
                ? t('overview.readiness.devicesReady', { online: onlineDevices, tools: detectedTools })
                : t('overview.readiness.devicesEmpty')
            }}
          </span>
        </span>
        <Icon name="next" :size="15" class="arrow" />
      </RouterLink>
    </section>
  </div>
</template>

<style scoped>
.start {
  display: grid;
  align-content: start;
  gap: 20px;
  max-width: 980px;
  padding-top: 6px;
  padding-bottom: 24px;
}

.hero {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 20px 28px;
  padding: 24px 26px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  overflow: hidden;
}

.hero-mark {
  position: relative;
  display: grid;
  place-items: center;
  width: 96px;
  height: 92px;
  flex: none;
}

.hero-glow {
  position: absolute;
  width: 160px;
  height: 160px;
  border-radius: 50%;
  background: radial-gradient(closest-side, rgb(251 150 120 / 0.3), rgb(155 125 240 / 0.14) 55%, transparent);
  opacity: 0.45;
  pointer-events: none;
}

.hero-prism {
  width: 94px;
  height: 88px;
}

.hero-body {
  display: grid;
  flex: 1;
  min-width: 240px;
  gap: 8px;
}

.hero-body h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 640;
  letter-spacing: -0.02em;
}

.hint {
  max-width: 600px;
  line-height: 1.55;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 6px;
}

.vendors {
  display: grid;
  gap: 10px;
}

.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.section-head h2 {
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  font-weight: 600;
}

.link-btn {
  cursor: pointer;
}

.link-btn:hover {
  color: var(--tp-text);
}

.vendor-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(178px, 1fr));
  gap: 10px;
}

.vendor-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s,
    background-color 0.16s,
    transform var(--tp-spring-time) var(--tp-spring);
}

.vendor-card:hover {
  border-color: var(--tp-secondary);
  background: var(--tp-soft);
}

.vendor-card:active {
  transform: scale(0.98);
}

.vendor-text {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.vendor-plus,
.arrow {
  flex: none;
  color: var(--tp-text-faint);
}

.readiness {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
}

.ready-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
  color: inherit;
  text-decoration: none;
  transition:
    border-color 0.16s,
    background-color 0.16s;
}

.ready-card:hover {
  border-color: var(--tp-secondary);
  background: var(--tp-soft);
}

.ready-text {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 3px;
}

.ready-text .tp-sub {
  line-height: 1.45;
}
</style>
