<script setup lang="ts">
import { computed, useId } from 'vue'

import { PRISM } from '@/app/theme'
import { rem } from '@/shared/lib/rem'

import { prismGeometry } from '../prism'

/**
 * The picture of the overview: light falls through a prism engraved with TP and becomes the bars at
 * its right, one ray per band. It only decorates; the bars themselves say the numbers.
 */
export interface RayBand {
  key: string
  color: string
  /** Nothing is known of it, or it is out of use. */
  dim: boolean
}

const props = defineProps<{
  bands: readonly RayBand[]
  small: boolean
  /** Changes on every refresh: a flash runs through. */
  pulse: number
}>()

const id = useId()
const g = computed(() => prismGeometry(props.bands.length, props.small))
const url = (name: string) => `url(#${id}-${name})`

const LETTER_T = 'M21 0H55a7 7 0 0 1 0 14H45V57a7 7 0 0 1-14 0V14H21a7 7 0 0 1 0-14Z'
const LETTER_P =
  'M66 7a7 7 0 0 1 7-7H86.5a20.5 20.5 0 0 1 0 41H80V57a7 7 0 0 1-14 0ZM80 14V27H86.5a6.5 6.5 0 0 0 0-13Z'
const SPARK = 'M0-8Q1.6-1.6 8 0Q1.6 1.6 0 8Q-1.6 1.6-8 0Q-1.6-1.6 0-8Z'
</script>

<template>
  <svg class="prism" :style="{ width: rem(g.width), height: rem(g.height) }" :viewBox="`0 0 ${g.width} ${g.height}`" fill="none" aria-hidden="true">
    <defs>
      <linearGradient :id="`${id}-beam`" gradientUnits="userSpaceOnUse" x1="0" :x2="g.x(-30)">
        <stop stop-color="var(--tp-beam)" stop-opacity="0" />
        <stop offset="0.6" stop-color="var(--tp-beam)" stop-opacity="0.8" />
        <stop offset="1" stop-color="var(--tp-beam-end)" />
      </linearGradient>
      <linearGradient :id="`${id}-glass`" gradientUnits="userSpaceOnUse" :x1="g.x(-50)" :y1="g.y(-50)" :x2="g.x(56)" :y2="g.y(50)">
        <stop :stop-color="PRISM.coral" stop-opacity="0.34" />
        <stop offset="0.5" :stop-color="PRISM.violet" stop-opacity="0.16" />
        <stop offset="1" :stop-color="PRISM.cyan" stop-opacity="0.38" />
      </linearGradient>
      <linearGradient :id="`${id}-sheen`" gradientUnits="userSpaceOnUse" :x1="g.x(-20)" :y1="g.y(-60)" :x2="g.x(20)" :y2="g.y(40)">
        <stop :stop-color="PRISM.light" stop-opacity="0.95" />
        <stop offset="1" :stop-color="PRISM.light" stop-opacity="0.12" />
      </linearGradient>
      <linearGradient :id="`${id}-edge`" gradientUnits="userSpaceOnUse" :x1="g.x(-60)" :y1="g.y(-60)" :x2="g.x(60)" :y2="g.y(50)">
        <stop :stop-color="PRISM.coral" />
        <stop offset="0.45" :stop-color="PRISM.lilac" />
        <stop offset="1" :stop-color="PRISM.cyan" />
      </linearGradient>
      <radialGradient :id="`${id}-glow`">
        <stop :stop-color="PRISM.glow" stop-opacity="0.9" />
        <stop offset="1" :stop-color="PRISM.glow" stop-opacity="0" />
      </radialGradient>
      <linearGradient
        v-for="(band, i) in bands"
        :id="`${id}-ray-${i}`"
        :key="band.key"
        gradientUnits="userSpaceOnUse"
        :x1="g.rays[i]!.start.x"
        :x2="g.width"
      >
        <stop :stop-color="band.dim ? 'var(--tp-text-faint)' : band.color" :stop-opacity="band.dim ? 0.15 : 0.55" />
        <stop offset="0.35" :stop-color="band.dim ? 'var(--tp-text-faint)' : band.color" :stop-opacity="band.dim ? 0.12 : 0.7" />
        <stop offset="1" :stop-color="band.dim ? 'var(--tp-track)' : band.color" />
      </linearGradient>
      <clipPath :id="`${id}-clip`"><path :d="g.triangle" /></clipPath>
    </defs>

    <ellipse :cx="g.x(6)" :cy="g.y(56)" :rx="62 * g.scale" :ry="7 * g.scale" fill="var(--tp-text)" opacity="0.07" />
    <circle :cx="g.x(-30)" :cy="g.y(4)" :r="26 * g.scale" :fill="url('glow')" />
    <path :d="g.beam" :stroke="url('beam')" :stroke-width="4 * g.scale" stroke-linecap="round" />
    <path :key="pulse" class="pulse" :d="g.pulse" pathLength="100" :stroke="PRISM.light" :stroke-width="5 * g.scale" stroke-linecap="round" />

    <g class="fan">
      <template v-for="(band, i) in bands" :key="band.key">
        <path :d="g.rays[i]!.outline" :fill="url(`ray-${i}`)" />
        <path
          :d="g.rays[i]!.inner"
          :stroke="band.dim ? 'var(--tp-text-faint)' : band.color"
          :stroke-opacity="band.dim ? 0.12 : 0.55"
          :stroke-width="1.5 * g.scale"
        />
      </template>
    </g>

    <path :d="g.triangle" :fill="url('glass')" />
    <g :clip-path="url('clip')">
      <path :d="`M${g.x(0)} ${g.y(-70)}L${g.x(-68)} ${g.y(54)}H${g.x(-22)}Z`" :fill="url('sheen')" opacity="var(--tp-sheen)" />
      <path :d="`M${g.x(0)} ${g.y(-66)}L${g.x(14)} ${g.y(52)}`" :stroke="PRISM.light" stroke-opacity="0.5" :stroke-width="1.2 * g.scale" />
    </g>
    <path :d="g.triangle" :stroke="url('edge')" :stroke-width="2.2 * g.scale" />
    <g :transform="`translate(${g.x(-26.5)} ${g.y(-3)}) scale(${0.44 * g.scale})`">
      <path :d="LETTER_T" fill="var(--tp-text)" />
      <path :d="LETTER_P" :fill="PRISM.letter" fill-rule="evenodd" />
    </g>
    <path :d="SPARK" :fill="PRISM.cyan" :transform="`translate(${g.x(0)} ${g.y(-27)}) scale(${g.scale})`" />
  </svg>
</template>

<style scoped>
.prism {
  display: block;
  overflow: visible;
}

.pulse {
  opacity: 0;
  stroke-dasharray: 14 100;
  animation: pulse 0.75s ease-in;
}

.fan {
  animation: fan 0.7s 0.1s var(--tp-spring) backwards;
}

@keyframes pulse {
  0% {
    opacity: 1;
    stroke-dashoffset: 14;
  }

  85% {
    opacity: 1;
  }

  100% {
    opacity: 0;
    stroke-dashoffset: -100;
  }
}

@keyframes fan {
  from {
    clip-path: inset(-20px 100% -20px 0);
  }

  to {
    clip-path: inset(-20px -20px -20px 0);
  }
}
</style>
