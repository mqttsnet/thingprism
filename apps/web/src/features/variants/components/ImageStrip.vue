<script setup lang="ts">
import { IconChevronLeft, IconChevronRight, IconPlus, IconX } from '@tabler/icons-vue'
import { NButton } from 'naive-ui'

import type { Picture } from '../post'

/** The pictures of a post, in publishing order: move, remove, add. */
const props = defineProps<{ images: Picture[]; urlOf: (assetId: string) => string; max: number; disabled?: boolean }>()
const emit = defineEmits<{ 'update:images': [Picture[]]; add: [] }>()

function move(index: number, by: number) {
  const next = [...props.images]
  const [item] = next.splice(index, 1)
  next.splice(index + by, 0, item!)
  emit('update:images', next)
}

function remove(index: number) {
  emit(
    'update:images',
    props.images.filter((_, i) => i !== index),
  )
}
</script>

<template>
  <div class="strip" data-testid="image-strip">
    <figure v-for="(image, index) in images" :key="`${image.assetId}-${index}`" class="item" :class="{ over: index >= max }">
      <img :src="urlOf(image.assetId)" :alt="image.caption || `第 ${index + 1} 张图片`" />
      <span class="number">{{ index + 1 }}</span>
      <div class="tools">
        <NButton size="tiny" circle secondary :disabled="disabled || index === 0" :aria-label="`前移第 ${index + 1} 张`" @click="move(index, -1)">
          <template #icon><IconChevronLeft :size="14" /></template>
        </NButton>
        <NButton
          size="tiny"
          circle
          secondary
          :disabled="disabled || index === images.length - 1"
          :aria-label="`后移第 ${index + 1} 张`"
          @click="move(index, 1)"
        >
          <template #icon><IconChevronRight :size="14" /></template>
        </NButton>
        <NButton size="tiny" circle secondary :disabled="disabled" :aria-label="`移除第 ${index + 1} 张`" @click="remove(index)">
          <template #icon><IconX :size="14" /></template>
        </NButton>
      </div>
    </figure>
    <button type="button" class="add" :disabled="disabled" @click="emit('add')">
      <IconPlus :size="20" />
      <span>添加图片</span>
    </button>
  </div>
</template>

<style scoped>
.strip {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: 8px;
}

.item,
.add {
  position: relative;
  aspect-ratio: 1;
  margin: 0;
  overflow: hidden;
  border-radius: var(--tp-radius);
}

.item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  background: var(--tp-media);
}

.item.over {
  outline: 2px solid var(--tp-error);
  outline-offset: -2px;
}

.number {
  position: absolute;
  top: 4px;
  left: 4px;
  min-width: 20px;
  padding: 0 6px;
  border-radius: 99px;
  background: color-mix(in srgb, var(--tp-media) 60%, transparent);
  color: var(--tp-on-media);
  font-size: 12px;
  line-height: 20px;
  text-align: center;
}

.tools {
  position: absolute;
  right: 4px;
  bottom: 4px;
  left: 4px;
  display: flex;
  justify-content: center;
  gap: 4px;
  opacity: 0;
  transition: opacity 0.15s;
}

.item:hover .tools,
.item:focus-within .tools {
  opacity: 1;
}

/* Touch screens have no hover. */
@media (hover: none) {
  .tools {
    opacity: 1;
  }
}

.add {
  display: grid;
  place-items: center;
  align-content: center;
  gap: 4px;
  border: 1px dashed var(--tp-border);
  background: none;
  color: var(--tp-text-muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.add:hover:not(:disabled) {
  border-color: var(--tp-primary);
  color: var(--tp-primary);
}
</style>
