<script setup lang="ts">
import { computed, useId } from 'vue'

import { PRISM } from '@/app/theme'
import VendorTiles from '@/features/accounts/components/VendorTiles.vue'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useAccountRights } from '@/features/accounts/useAccountRights'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import UiButton from '@/shared/ui/UiButton.vue'

import PrismGlass from './PrismGlass.vue'

/** No account yet: what this is, and the two ways to begin. */
const emit = defineEmits<{ import: [] }>()

const id = useId()
const { manages, uses } = useAccountRights()
const signIn = useSignInFlow()
const { vendors } = useVendors()
const MOST = 10
const featured = computed(() => vendors.value.filter((v) => !v.added).slice(0, MOST))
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

      <h2>{{ t('overview.heroTitle') }}</h2>
      <p class="tp-sub">{{ t('overview.heroHint') }}</p>
      <div v-if="uses" class="actions">
        <UiButton kind="primary" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('overview.addAccount') }}</UiButton>
        <UiButton v-if="manages" icon="radar" @click="emit('import')">{{ t('accounts.importing.scan') }}</UiButton>
      </div>
    </section>

    <!-- The same dialog, one step further. -->
    <VendorTiles v-if="uses" :vendors="featured" :label="t('overview.quickVendors')" @pick="(vendorId) => signIn.open({ kind: 'add', vendorId })" />
  </div>
</template>

<style scoped>
.start {
  display: grid;
  align-content: center;
  justify-items: center;
  gap: 34px;
  padding: 16px 0 24px;
}

.hero {
  display: grid;
  justify-items: center;
  gap: 8px;
  max-width: 460px;
  text-align: center;
}

.hero-stage {
  position: relative;
  display: grid;
  place-items: center;
  width: 260px;
  height: 128px;
  margin-bottom: 14px;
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

h2 {
  font-size: 21px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 12px;
}
</style>
