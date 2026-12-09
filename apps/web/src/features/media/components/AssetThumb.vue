<script setup lang="ts">
import { IconPhotoOff, IconPlayerPlayFilled } from '@tabler/icons-vue'
import { ref } from 'vue'

import type { Asset } from '../api'

/** Square-ish preview of an asset: the image itself, or a video's first frame. */
defineProps<{ asset: Asset }>()
const broken = ref(false)
</script>

<template>
  <div class="thumb">
    <div v-if="broken" class="missing" title="素材文件缺失">
      <IconPhotoOff :size="28" stroke="1.5" />
      <span>文件缺失</span>
    </div>
    <img
      v-else-if="asset.kind === 'image'"
      :src="asset.content_url"
      :alt="asset.name"
      loading="lazy"
      @error="broken = true"
    />
    <template v-else>
      <video :src="asset.content_url" muted preload="metadata" @error="broken = true" />
      <span class="play"><IconPlayerPlayFilled :size="18" /></span>
    </template>
  </div>
</template>

<style scoped>
.thumb {
  position: relative;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

img,
video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.play {
  position: absolute;
  right: 8px;
  bottom: 8px;
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  color: #fff;
  background: rgb(0 0 0 / 0.55);
}

.missing {
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 4px;
  height: 100%;
  font-size: 12px;
  color: var(--tp-text-muted);
}
</style>
