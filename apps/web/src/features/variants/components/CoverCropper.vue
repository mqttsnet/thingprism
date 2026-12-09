<script setup lang="ts">
import { NButton, NModal, NRadioButton, NRadioGroup, NSlider, useMessage } from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { ratioValue } from '../post'

/**
 * Crop a cover to one of the platform's aspect ratios. The crop is drawn in the browser at the
 * picture's full resolution and uploaded as a new image; the original stays untouched.
 */
const props = defineProps<{ show: boolean; src: string | null; name: string; ratios: string[] }>()
const emit = defineEmits<{ 'update:show': [boolean]; cropped: [File] }>()
const message = useMessage()

const ratio = ref(props.ratios[0] ?? '3:4')
const zoom = ref(100)
const natural = reactive({ width: 0, height: 0 })
/** Top-left of the crop, as a fraction of the room left to move in. */
const offset = reactive({ x: 0.5, y: 0.5 })
const image = ref<HTMLImageElement>()
const saving = ref(false)

watch(
  () => props.show,
  (show) => {
    if (!show) return
    ratio.value = props.ratios[0] ?? '3:4'
    zoom.value = 100
    Object.assign(offset, { x: 0.5, y: 0.5 })
  },
)

function onLoad() {
  natural.width = image.value?.naturalWidth ?? 0
  natural.height = image.value?.naturalHeight ?? 0
}

/** The crop in source pixels: the largest rectangle of the ratio, scaled by zoom, placed by offset. */
const crop = computed(() => {
  const r = ratioValue(ratio.value)
  if (!natural.width || !natural.height) return { x: 0, y: 0, width: 0, height: 0 }
  let width = natural.width
  let height = width / r
  if (height > natural.height) {
    height = natural.height
    width = height * r
  }
  width *= zoom.value / 100
  height *= zoom.value / 100
  return {
    x: (natural.width - width) * offset.x,
    y: (natural.height - height) * offset.y,
    width,
    height,
  }
})

/** Small pictures are shown enlarged and large ones shrunk, so the stage is always a usable size. */
const stageStyle = computed(() => {
  if (!natural.width || !natural.height) return {}
  const ratio = natural.width / natural.height
  return { aspectRatio: `${natural.width} / ${natural.height}`, width: `min(100%, calc(min(420px, 56vh) * ${ratio.toFixed(4)}))` }
})

const frame = computed(() => {
  const c = crop.value
  if (!natural.width) return {}
  return {
    left: `${(c.x / natural.width) * 100}%`,
    top: `${(c.y / natural.height) * 100}%`,
    width: `${(c.width / natural.width) * 100}%`,
    height: `${(c.height / natural.height) * 100}%`,
  }
})

let drag: { startX: number; startY: number; x: number; y: number; w: number; h: number } | null = null

function onPointerDown(event: PointerEvent) {
  const box = (event.currentTarget as HTMLElement).parentElement!.getBoundingClientRect()
  drag = { startX: event.clientX, startY: event.clientY, x: offset.x, y: offset.y, w: box.width, h: box.height }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent) {
  if (!drag || !natural.width) return
  const c = crop.value
  const roomX = ((natural.width - c.width) / natural.width) * drag.w
  const roomY = ((natural.height - c.height) / natural.height) * drag.h
  const clamp = (v: number) => Math.min(1, Math.max(0, v))
  offset.x = roomX > 0 ? clamp(drag.x + (event.clientX - drag.startX) / roomX) : 0.5
  offset.y = roomY > 0 ? clamp(drag.y + (event.clientY - drag.startY) / roomY) : 0.5
}

function onPointerUp() {
  drag = null
}

async function save() {
  const source = image.value
  const c = crop.value
  if (!source || !c.width) return
  saving.value = true
  try {
    const longest = 2160
    const scale = Math.min(1, longest / Math.max(c.width, c.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(c.width * scale)
    canvas.height = Math.round(c.height * scale)
    canvas.getContext('2d')!.drawImage(source, c.x, c.y, c.width, c.height, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92))
    if (!blob) throw new Error('canvas')
    const stem = props.name.replace(/\.[^.]+$/, '') || '封面'
    emit('cropped', new File([blob], `${stem}-封面${ratio.value.replace(':', 'x')}.jpg`, { type: 'image/jpeg' }))
    emit('update:show', false)
  } catch {
    message.error('这张图片无法裁切，请换一张')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    title="裁切封面"
    style="width: min(720px, 94vw)"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <div class="controls">
      <NRadioGroup v-model:value="ratio" size="small" name="ratio">
        <NRadioButton v-for="r in ratios" :key="r" :value="r">{{ r }}</NRadioButton>
      </NRadioGroup>
      <div class="zoom">
        <span class="tp-muted label">范围</span>
        <NSlider v-model:value="zoom" :min="40" :max="100" :step="1" :tooltip="false" aria-label="裁切范围" />
      </div>
    </div>
    <div v-if="src" class="stage" :style="stageStyle">
      <img ref="image" :src="src" alt="要裁切的图片" @load="onLoad" />
      <div
        class="frame"
        :style="frame"
        role="slider"
        aria-label="拖动调整裁切位置"
        :aria-valuenow="Math.round(offset.x * 100)"
        tabindex="0"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
      />
    </div>
    <p class="tp-muted hint">拖动框选位置，用「范围」放大或缩小。裁切后另存为新图片，原图不变。</p>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :loading="saving" :disabled="!natural.width" @click="save">裁切并设为封面</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
}

.zoom {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-width: 200px;
}

.stage {
  position: relative;
  width: fit-content;
  max-width: 100%;
  margin: 0 auto;
  overflow: hidden;
  user-select: none;
}

.stage img {
  display: block;
  width: 100%;
  height: 100%;
}

.label {
  flex: none;
}

.frame {
  position: absolute;
  box-shadow: 0 0 0 9999px color-mix(in srgb, var(--tp-media) 55%, transparent);
  outline: 2px solid var(--tp-on-media);
  cursor: move;
  touch-action: none;
}

.hint {
  margin: 12px 0 0;
  font-size: 12px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
