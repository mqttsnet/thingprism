<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'

import { i18n } from '@/shared/i18n/text'
import { useMedia } from '@/shared/lib/useMedia'

import { readable, type BoardMessage } from '../content'
import BoardFloat from '../surface/BoardFloat.vue'
import BoardGround from '../surface/BoardGround.vue'
import GlancePanel from '../surface/GlancePanel.vue'
import type { Material } from '../surface/view'
import type { BoardShell } from './shell'

/** What a window of the desktop app shows: the board, or the glance under the tray icon. */
const props = defineProps<{ part: 'board' | 'glance'; shell: BoardShell; /** Glass of our own, where the page itself lies under it. */ material?: Material }>()

/** Room for the shadow, and above for the three buttons. */
const MARGIN = 24
const GLANCE_CORNER = 20

const message = shallowRef<BoardMessage | null>(null)
let told = false
onScopeDispose(
  props.shell.onFilled((next) => {
    told = true
    message.value = next
  }),
)
// What was heard meanwhile is newer than the answer.
void props.shell.ready().then((first) => told || (message.value = first))

const content = computed(() => readable(message.value?.content))
const look = computed(() => message.value?.look)
const systemDark = useMedia('(prefers-color-scheme: dark)')
const systemStill = useMedia('(prefers-reduced-motion: reduce)')
const dark = computed(() => (look.value?.colour === 'auto' ? systemDark.value : look.value?.colour === 'dark'))
const material = computed((): Material => props.material ?? (message.value?.glass ? 'native' : 'solid'))
/** Above and below the glance: no more than there is to the icon, or its window lies over the icon and takes the clicks. */
const glanceMargin = computed(() => (material.value === 'native' ? 6 : 12))

watch(
  () => content.value?.language,
  (language) => {
    if (!language) return
    i18n.global.locale.value = language
    document.documentElement.lang = language
  },
  { immediate: true },
)
watch(
  () => systemStill.value || !!look.value?.still,
  (still) => (document.documentElement.dataset.motion = still ? 'less' : 'full'),
  { immediate: true },
)

// ---------------------------------------------------------------- the glance is as high as what is in it

const panel = ref<HTMLElement | null>(null)
const observer = globalThis.ResizeObserver && new ResizeObserver(measure)
function measure() {
  if (!panel.value?.offsetHeight) return
  const { offsetWidth: w, offsetHeight: h } = panel.value
  props.shell.shape({ width: w + 2 * MARGIN, height: h + 2 * glanceMargin.value, cards: [{ id: 'peek', x: MARGIN, y: glanceMargin.value, w, h, r: GLANCE_CORNER }] })
}
watch(panel, (now, before) => (before && observer?.unobserve(before), now && observer?.observe(now)), { flush: 'post' })
onScopeDispose(() => observer?.disconnect())
</script>

<template>
  <BoardGround v-if="message && content && look" class="ground" :content="content" :dark="dark" :material="material" :clear="look.clear">
    <BoardFloat
      v-if="part === 'board'"
      :look="look"
      :side="message.side"
      :held="message.held"
      :margin="MARGIN"
      :at-once="material === 'native'"
      :still-over="shell.over"
      @do="shell.do"
      @shape="shell.shape"
      @drag="shell.drag"
    />
    <div v-else ref="panel" class="peek" :style="{ margin: `${glanceMargin}px ${MARGIN}px` }" @contextmenu.prevent>
      <GlancePanel :pinned="message.pinned" :board-on="look.on" has-board @do="shell.do" />
    </div>
  </BoardGround>
</template>

<style scoped>
.ground {
  position: absolute;
  inset: 0;
}

.peek {
  width: max-content;
}
</style>
