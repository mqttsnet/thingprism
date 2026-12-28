<script setup lang="ts">
import { useId } from 'vue'

import { PRISM } from '@/app/theme'

/** The glass in the middle of the overview, engraved with TP. The light runs on the canvas below it. */
const id = useId()
const url = (name: string) => `url(#${id}-${name})`

const TRIANGLE = 'M0-66Q4-66 7-60L62 41Q66 50 56 50H-56Q-66 50-62 41L-7-60Q-4-66 0-66Z'
const LETTER_T = 'M21 0H55a7 7 0 0 1 0 14H45V57a7 7 0 0 1-14 0V14H21a7 7 0 0 1 0-14Z'
const LETTER_P =
  'M66 7a7 7 0 0 1 7-7H86.5a20.5 20.5 0 0 1 0 41H80V57a7 7 0 0 1-14 0ZM80 14V27H86.5a6.5 6.5 0 0 0 0-13Z'
</script>

<template>
  <svg class="glass" viewBox="-76 -76 152 142" fill="none" aria-hidden="true">
    <defs>
      <linearGradient :id="`${id}-body`" x1="0.1" y1="0" x2="0.9" y2="1">
        <stop :stop-color="PRISM.coral" stop-opacity="0.26" />
        <stop offset="0.5" :stop-color="PRISM.violet" stop-opacity="0.1" />
        <stop offset="1" :stop-color="PRISM.cyan" stop-opacity="0.3" />
      </linearGradient>
      <linearGradient :id="`${id}-sheen`" x1="0.3" y1="0" x2="0.6" y2="1">
        <stop :stop-color="PRISM.light" stop-opacity="0.9" />
        <stop offset="1" :stop-color="PRISM.light" stop-opacity="0" />
      </linearGradient>
      <linearGradient :id="`${id}-edge`" x1="0" y1="0" x2="1" y2="1">
        <stop :stop-color="PRISM.coral" />
        <stop offset="0.45" :stop-color="PRISM.lilac" />
        <stop offset="1" :stop-color="PRISM.cyan" />
      </linearGradient>
      <clipPath :id="`${id}-clip`"><path :d="TRIANGLE" /></clipPath>
    </defs>
    <path :d="TRIANGLE" :fill="url('body')" />
    <g :clip-path="url('clip')">
      <path d="M0-72L-70 54H-26Z" :fill="url('sheen')" opacity="var(--tp-sheen)" />
      <path d="M0-66L15 52" :stroke="PRISM.light" stroke-opacity="0.45" />
      <path d="M-62 48H62" :stroke="PRISM.light" stroke-opacity="0.5" stroke-width="1.4" />
    </g>
    <path :d="TRIANGLE" :stroke="url('edge')" stroke-width="1.6" />
    <g transform="translate(-26.5 -3) scale(0.44)">
      <path :d="LETTER_T" fill="var(--tp-text)" />
      <path :d="LETTER_P" :fill="PRISM.letter" fill-rule="evenodd" />
    </g>
  </svg>
</template>

<style scoped>
.glass {
  display: block;
  width: 152px;
  height: 142px;
}

:root[data-theme='light'] .glass {
  filter: drop-shadow(0 10px 18px rgb(90 80 150 / 0.13));
}
</style>
