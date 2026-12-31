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

const lowerCurrent = computed(() => lower.value.some((p) => p.key === props.current))
/** Whether the pages go on above or below what is seen. */
const more = ref({ above: false, below: false })

function measure() {
  const box = rail.value
  if (box) more.value = { above: box.scrollTop > 1, below: box.scrollTop + box.clientHeight < box.scrollHeight - 1 }
}

function place() {
  const item = rail.value?.querySelector<HTMLElement>('[aria-current]')
  plate.value = item ? { top: item.offsetTop, height: item.offsetHeight } : null
  measure()
}

/** The page somebody is on is in sight, also when a link led there. */
async function follow() {
  await nextTick()
  rail.value?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' })
  place()
}

watch(() => [props.current, props.pages], follow)

let observer: ResizeObserver | undefined
onMounted(() => {
  void follow()
  requestAnimationFrame(() => (settled.value = true))
  observer = new ResizeObserver(place)
  observer.observe(rail.value!)
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <nav class="rail" :class="look.look.rail" :aria-label="t('nav.main')">
    <BrandLogo mark-only :height="look.look.rail === 'slim' ? 32 : 36" class="logo" />
    <div ref="rail" class="pages" :class="{ above: more.above, below: more.below }" @scroll.passive="measure">
      <i v-if="plate" class="plate" :class="{ settled }" aria-hidden="true" :style="{ height: `${plate.height}px`, transform: `translateY(${plate.top}px)` }" />
      <RailItem v-for="page in main" :key="page.key" :page="page" :workspace-id="workspaceId" :current="page.key === current" />
    </div>
    <div class="lower">
      <i v-if="lowerCurrent" class="plate whole" aria-hidden="true" />
      <RailItem v-for="page in lower" :key="page.key" :page="page" :workspace-id="workspaceId" :current="page.key === current" />
    </div>
  </nav>
</template>

<style scoped>
.rail {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-height: 0;
  padding: 4px;
}

/* In a low window the pages scroll; 设置 below them stays where it is. */
.pages {
  position: relative;
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  scrollbar-width: none;
}

.above {
  --above: 26px;
}

.below {
  --below: 26px;
}

/* Fades out where it goes on. */
.above,
.below {
  mask-image: linear-gradient(transparent, #000 var(--above, 0px), #000 calc(100% - var(--below, 0px)), transparent);
}

.lower {
  position: relative;
  display: grid;
  flex: none;
  gap: 2px;
  padding-top: 4px;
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
  right: 0;
  left: 0;
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

.whole {
  top: 4px;
  bottom: 0;
}

[data-theme='dark'] .plate {
  background: var(--tp-soft-strong);
}

.settled {
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    height var(--tp-spring-time) var(--tp-spring);
}
</style>
