<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { t } from '@/shared/i18n/text'

import BrandLogo from '../BrandLogo.vue'
import { useLook } from '../look'
import type { NavPage } from '../navigation'
import RailItem from './RailItem.vue'

/** The rail at the left. A white plate slides behind the page you are on. */
const props = defineProps<{ pages: readonly NavPage[]; workspaceId: string; current: string }>()

const look = useLook()
const main = computed(() => props.pages.filter((p) => p.place === 'main'))
const lower = computed(() => props.pages.filter((p) => p.place === 'lower'))

const rail = ref<HTMLElement | null>(null)
const plate = ref<{ top: number; height: number } | null>(null)
/** The plate appears in place first, and only then moves. */
const settled = ref(false)

function place() {
  const item = rail.value?.querySelector<HTMLElement>('[aria-current]')
  plate.value = item ? { top: item.offsetTop, height: item.offsetHeight } : null
}

watch(() => [props.current, props.pages], () => nextTick(place))

let observer: ResizeObserver | undefined
onMounted(() => {
  place()
  requestAnimationFrame(() => (settled.value = true))
  observer = new ResizeObserver(place)
  observer.observe(rail.value!)
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <nav ref="rail" class="rail" :class="look.look.rail" :aria-label="t('nav.main')">
    <i
      v-if="plate"
      class="plate"
      :class="{ settled }"
      aria-hidden="true"
      :style="{ height: `${plate.height}px`, transform: `translateY(${plate.top}px)` }"
    />
    <BrandLogo mark-only :height="look.look.rail === 'slim' ? 32 : 36" class="logo" />
    <RailItem v-for="page in main" :key="page.key" :page="page" :workspace-id="workspaceId" :current="page.key === current" />
    <span class="tp-spacer" />
    <RailItem v-for="page in lower" :key="page.key" :page="page" :workspace-id="workspaceId" :current="page.key === current" />
  </nav>
</template>

<style scoped>
.rail {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 2px;
  overflow-x: hidden;
  overflow-y: auto;
  padding: 4px;
  scrollbar-width: none;
}

.logo {
  flex: none;
  align-self: center;
  margin: 4px 0 12px;
}

.wide .logo {
  align-self: flex-start;
  margin-left: 8px;
}

.plate {
  position: absolute;
  top: 0;
  right: 4px;
  left: 4px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

[data-theme='dark'] .plate {
  background: var(--tp-soft-strong);
}

.settled {
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    height var(--tp-spring-time) var(--tp-spring);
}

.tp-spacer {
  min-height: 8px;
}
</style>
