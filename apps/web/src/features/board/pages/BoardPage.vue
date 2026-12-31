<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'

import { useLook } from '@/app/look'
import { locale, t } from '@/shared/i18n/text'
import { useMedia } from '@/shared/lib/useMedia'
import { board as shell, type BoardAbilities } from '@/shared/native/board'
import { operatingSystem } from '@/shared/native/platform'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { newItem, nextId } from '../choices'
import BoardCanvas from '../components/BoardCanvas.vue'
import BoardInspector from '../components/BoardInspector.vue'
import BoardLibrary from '../components/BoardLibrary.vue'
import { MOST_ITEMS, type BoardContent, type BoardItem, type BoardKind } from '../content'
import { sampleContent } from '../sample'
import { useBoard } from '../store'
import { useBoardFacts } from '../useBoardFacts'

/** 设置 → 悬浮看板: what is on the board and how it looks, and the tray icon. Everything holds at once; there is no 保存. */
const board = useBoard()
const look = useLook()
const abilities = shallowRef<BoardAbilities | null>(null)
onMounted(async () => (abilities.value = await shell.read()))

const facts = useBoardFacts({ look: () => board.look, wanted: true })
const at = new Date()
const sample = computed(() => sampleContent(locale.value, at))
const content = computed(() => (facts.value ? ({ ...facts.value, at: at.toISOString() } as BoardContent) : null))
/** Before there is an account a board of empty cards would say nothing about itself. */
const shown = computed(() => (content.value?.accounts.length ? content.value : sample.value))
/** A card one has no facts for is shown with invented ones: here it is a picture of what it can be. */
const library = computed((): BoardContent => {
  const own = shown.value
  const { windows, tokens, pools, proxies, gateway } = sample.value
  if (own === sample.value) return own
  return {
    ...own,
    windows: own.windows.length ? own.windows : windows,
    tokens: own.tokens ?? tokens,
    pools: own.pools.length ? own.pools : pools.map((pool) => ({ ...pool, next: own.accounts[0]!.id })),
    proxies: own.proxies.length ? own.proxies : proxies,
    gateway: own.gateway ?? gateway,
  }
})

/** On the desktop the system's colours count; on our own page those of the page. */
const systemDark = useMedia('(prefers-color-scheme: dark)')
const dark = computed(() => (board.look.colour === 'auto' ? (abilities.value ? systemDark.value : look.dark) : board.look.colour === 'dark'))

const selected = ref<string | null>(null)
const item = computed(() => board.items.find((entry) => entry.id === selected.value))
const canvas = ref<InstanceType<typeof BoardCanvas> | null>(null)
const inspector = ref<InstanceType<typeof BoardInspector> | null>(null)
/** For whoever does not see the cards move. */
const said = ref('')

const nameOf = (kind: BoardKind) => t(`board.kinds.${kind}.name`)

function add(kind: BoardKind) {
  const id = board.add(kind)
  if (!id) return void toastDone(t('board.full'))
  selected.value = id
  said.value = t('board.added', { name: nameOf(kind), place: board.items.length })
}

function take(event: PointerEvent, card: BoardItem, from: HTMLElement) {
  if (board.items.length >= MOST_ITEMS) return void (event.button === 0 && toastDone(t('board.full')))
  canvas.value?.take(event, () => newItem(nextId(board.items), card.kind), from, () => add(card.kind))
}

function remove(id: string) {
  const gone = board.items.find((entry) => entry.id === id)
  if (!gone) return
  const back = board.remove(id)
  if (selected.value === id) selected.value = null
  toastDone(t('board.removed', { name: nameOf(gone.kind) }), { label: t('common.undo'), run: back })
}

const openInspector = () => void nextTick(() => inspector.value?.focus())
function closeInspector() {
  const id = selected.value
  selected.value = null
  void nextTick(() => document.querySelector<HTMLElement>(`[data-item="${id}"] .handle`)?.focus())
}

const about = computed(() => {
  if (!board.look.on) return t(abilities.value?.board ? 'board.whenOn' : 'board.whenOnHere')
  return t(abilities.value?.board ? 'board.about' : 'board.aboutHere')
})
const beside = computed({ get: () => board.glance.beside, set: (value) => value && board.setGlance('beside', value) })
</script>

<template>
  <PageHead class="wide" :title="t('board.title')" :description="about">
    <UiSwitch :model-value="board.look.on" :label="t('board.turnOn')" @update:model-value="(on) => board.set('on', on)" />
  </PageHead>
  <div class="tp-scroll">
    <div class="editor wide">
      <div class="left">
        <BoardCanvas ref="canvas" v-model:selected="selected" :content="shown" :dark="dark" @say="said = $event" @remove="remove" @open="openInspector" />
        <p class="tp-sub tip">{{ t('board.tip') }}</p>
        <BoardLibrary :content="library" @take="take" @add="add" />
      </div>
      <BoardInspector ref="inspector" :item="item" :content="shown" :abilities="abilities" @back="closeInspector" @remove="remove" />
    </div>
    <p class="tp-visually-hidden" aria-live="polite">{{ said }}</p>

    <section v-if="abilities?.glance || abilities?.beside" class="tray wide">
      <h2>{{ t(operatingSystem() === 'mac' ? 'board.tray.mac' : 'board.tray.other') }}</h2>
      <SettingRow v-if="abilities.beside" :title="t('board.tray.beside')" :description="t('board.tray.besideHint')">
        <Segmented v-model="beside" :label="t('board.tray.beside')" :options="(['none', 'percent', 'ring'] as const).map((value) => ({ value, label: t(`board.tray.${value}`) }))" />
      </SettingRow>
      <SettingRow v-if="abilities.glance" :title="t('board.tray.hover')" :description="t('board.tray.hoverHint')">
        <UiSwitch :model-value="board.glance.hover" :label="t('board.tray.hover')" @update:model-value="(on) => board.setGlance('hover', on)" />
      </SettingRow>
    </section>
  </div>
</template>

<style scoped>
.wide {
  max-width: 1040px;
}

.editor {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 232px;
  gap: 24px;
  padding: 4px 4px 0 2px;
}

.left {
  min-width: 0;
}

.tip {
  margin: 8px 2px 12px;
}

.tray {
  padding: 0 4px 0 2px;
}

.tray h2 {
  margin: 24px 0 4px;
  font-size: 14px;
  font-weight: 600;
}

@container page (max-width: 760px) {
  .editor {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 760px) {
  .editor {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
