<script setup lang="ts">
import { computed, useId } from 'vue'
import { useRouter } from 'vue-router'

import { PRISM } from '@/app/theme'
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

/** Zero-account launchpad featuring the prototype's animated prism spectrum refraction + quick setup. */
const emit = defineEmits<{ import: [] }>()

const id = useId()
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
      <div class="hero-stage" aria-hidden="true">
        <i class="hero-glow" />
        <svg class="spectrum" viewBox="0 0 260 128" fill="none">
          <defs>
            <linearGradient :id="`${id}-in`" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0" stop-color="var(--tp-beam)" stop-opacity="0.15" />
              <stop offset="1" stop-color="var(--tp-beam-end)" stop-opacity="0.92" />
            </linearGradient>
          </defs>
          <!-- Incoming white/coral beam entering the glass prism -->
          <path d="M4 68 C 40 68, 56 68, 86 68" :stroke="`url(#${id}-in)`" stroke-width="2.4" stroke-linecap="round" />
          <path
            class="beam-pulse"
            d="M4 68 C 40 68, 56 68, 86 68"
            :stroke="PRISM.coral"
            stroke-width="2.8"
            stroke-linecap="round"
            pathLength="100"
          />
          <!-- Refracted spectrum fan exiting the prism -->
          <g class="fan">
            <path d="M132 42 C 176 34, 206 18, 252 16" :stroke="PRISM.coral" stroke-opacity="0.88" stroke-width="2.2" stroke-linecap="round" />
            <path d="M138 52 C 180 48, 210 42, 252 40" stroke="var(--tp-hue-1)" stroke-opacity="0.82" stroke-width="2" stroke-linecap="round" />
            <path d="M142 64 C 184 64, 214 64, 252 64" stroke="var(--tp-hue-2)" stroke-opacity="0.82" stroke-width="2" stroke-linecap="round" />
            <path d="M138 76 C 180 80, 210 86, 252 88" :stroke="PRISM.cyan" stroke-opacity="0.88" stroke-width="2.2" stroke-linecap="round" />
            <path d="M132 86 C 176 94, 206 110, 252 112" :stroke="PRISM.violet" stroke-opacity="0.82" stroke-width="2" stroke-linecap="round" />
            <circle cx="252" cy="16" r="3" :fill="PRISM.coral" />
            <circle cx="252" cy="40" r="2.6" fill="var(--tp-hue-1)" />
            <circle cx="252" cy="64" r="2.6" fill="var(--tp-hue-2)" />
            <circle cx="252" cy="88" r="3" :fill="PRISM.cyan" />
            <circle cx="252" cy="112" r="2.6" :fill="PRISM.violet" />
          </g>
        </svg>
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
  gap: 22px;
  max-width: 1020px;
  padding-top: 8px;
  padding-bottom: 24px;
}

.hero {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 20px 34px;
  padding: 20px 6px 12px;
  overflow: hidden;
}

.hero-stage {
  position: relative;
  display: grid;
  place-items: center;
  width: 260px;
  height: 128px;
  flex: none;
}

.spectrum {
  position: absolute;
  inset: 0;
  width: 260px;
  height: 128px;
  overflow: visible;
}

.hero-glow {
  position: absolute;
  left: 112px;
  top: 64px;
  width: 190px;
  height: 190px;
  margin: -95px 0 0 -95px;
  border-radius: 50%;
  background: radial-gradient(closest-side, rgb(251 150 120 / 0.34), rgb(155 125 240 / 0.16) 52%, transparent);
  opacity: 0.42;
  pointer-events: none;
}

.hero-prism {
  position: absolute;
  left: 112px;
  top: 64px;
  width: 110px;
  height: 102px;
  margin: -54px 0 0 -55px;
  pointer-events: none;
}

.beam-pulse {
  opacity: 0;
  stroke-dasharray: 22 100;
  filter: drop-shadow(0 0 5px rgb(251 150 120 / 0.85));
}

@media (prefers-reduced-motion: no-preference) {
  .fan {
    animation: fan-in 0.72s 0.1s var(--tp-spring) backwards;
  }

  .beam-pulse {
    animation: beam-travel 2.8s 0.4s ease-in-out infinite;
  }

  @keyframes fan-in {
    from {
      clip-path: inset(-12px 100% -12px 0);
    }

    to {
      clip-path: inset(-12px -12px -12px 0);
    }
  }

  @keyframes beam-travel {
    0% {
      stroke-dashoffset: 24;
      opacity: 0;
    }

    12% {
      opacity: 1;
    }

    45% {
      stroke-dashoffset: -102;
      opacity: 1;
    }

    52%,
    100% {
      stroke-dashoffset: -102;
      opacity: 0;
    }
  }
}

.hero-body {
  display: grid;
  flex: 1;
  min-width: 260px;
  gap: 8px;
}

.hero-body h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

.hint {
  max-width: 580px;
  line-height: 1.55;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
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
  font-size: 12.5px;
  font-weight: 550;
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
  transition-duration: 0.06s;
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
  padding: 13px 14px;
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
