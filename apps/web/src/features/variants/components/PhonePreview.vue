<script setup lang="ts">
import {
  IconBookmark,
  IconHeart,
  IconMessageCircle,
  IconPhoto,
  IconPlayerPlayFilled,
  IconShare3,
} from '@tabler/icons-vue'
import { computed, ref, watch } from 'vue'

import type { Platform } from '../api'
import { ratioValue } from '../post'

/**
 * How the post will roughly look in the platform's app: a neutral phone frame with the platform's
 * layout (note, short video or second-hand listing). It is a preview of content and lengths, not a
 * copy of any app's design.
 */
const props = defineProps<{
  platform: Platform
  format: string
  title: string
  text: string
  tags: string[]
  images: string[]
  cover: string | null
  video: string | null
  price?: string
  author: string
}>()

const page = ref(0)
const slides = computed(() => {
  const list = props.format === 'video' ? [] : [...props.images]
  if (props.cover && props.format !== 'video') list.splice(0, 0, props.cover)
  return [...new Set(list)]
})
watch(slides, (s) => (page.value = Math.min(page.value, Math.max(s.length - 1, 0))))
const layout = computed(() => (props.format === 'goods' ? 'goods' : props.format === 'video' || props.platform.preview === 'video' ? 'video' : 'note'))
const aspect = computed(() => ratioValue(props.platform.cover_ratios[0] ?? '3:4'))
const poster = computed(() => props.cover ?? props.images[0] ?? null)
const titleInText = computed(() => props.platform.title_max === null)
const tagLine = computed(() => props.tags.map((t) => `#${t}`).join(' '))
/** A listing has no separate title: it is the first line of the description. */
const bodyText = computed(() => (layout.value === 'goods' && props.title ? `${props.title}\n${props.text}` : props.text))
</script>

<template>
  <div class="phone" :class="`layout-${layout}`" :aria-label="`${platform.name}预览`" data-testid="phone-preview">
    <div class="screen">
      <!-- Short video: full screen, text over the picture. -->
      <template v-if="layout === 'video'">
        <div class="stage">
          <video v-if="format === 'video' && video" :src="video" :poster="poster ?? undefined" muted playsinline preload="metadata" />
          <img v-else-if="poster || slides[page]" :src="(format === 'video' ? poster : slides[page]) ?? ''" alt="" />
          <div v-else class="placeholder"><IconPlayerPlayFilled :size="32" /><span>{{ format === 'video' ? '还没有选择视频' : '还没有图片' }}</span></div>
          <div class="rail">
            <span><IconHeart :size="22" /></span>
            <span><IconMessageCircle :size="22" /></span>
            <span><IconBookmark :size="22" /></span>
            <span><IconShare3 :size="22" /></span>
          </div>
          <div class="overlay">
            <strong>@{{ author }}</strong>
            <p v-if="title && !titleInText" class="v-title">{{ title }}</p>
            <p class="v-text">
              <template v-if="titleInText && title">{{ title }} </template>{{ text }}
              <span v-if="tagLine" class="tags">{{ tagLine }}</span>
            </p>
          </div>
          <span v-if="format !== 'video' && slides.length > 1" class="count">{{ page + 1 }}/{{ slides.length }}</span>
        </div>
      </template>

      <!-- Note and listing: pictures on top, text below. -->
      <template v-else>
        <div class="gallery" :style="{ aspectRatio: layout === 'goods' ? '1' : String(aspect) }">
          <img v-if="slides[page]" :src="slides[page]" alt="" />
          <div v-else class="placeholder"><IconPhoto :size="32" /><span>还没有图片</span></div>
          <div v-if="slides.length > 1" class="dots">
            <button
              v-for="(_, index) in slides"
              :key="index"
              type="button"
              :class="{ on: index === page }"
              :aria-label="`第 ${index + 1} 张`"
              @click="page = index"
            />
          </div>
        </div>
        <div class="body">
          <p v-if="layout === 'goods'" class="price">
            <template v-if="price">¥<b>{{ price }}</b></template>
            <span v-else class="tp-muted">未填写售价</span>
          </p>
          <h4 v-if="title && layout !== 'goods'" class="n-title">{{ title }}</h4>
          <p class="n-text">{{ bodyText }}</p>
          <p v-if="tagLine" class="tags">{{ tagLine }}</p>
        </div>
        <div class="bar">
          <span class="author">{{ author }}</span>
          <span class="icons">
            <template v-if="layout === 'goods'"><span class="want">我想要</span></template>
            <template v-else>
              <IconHeart :size="18" />
              <IconBookmark :size="18" />
              <IconMessageCircle :size="18" />
            </template>
          </span>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.phone {
  width: 300px;
  max-width: 100%;
  margin: 0 auto;
  padding: 10px;
  border: 1px solid var(--tp-border);
  border-radius: 36px;
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
}

.screen {
  display: flex;
  flex-direction: column;
  height: 560px;
  overflow: hidden;
  border-radius: 28px;
  background: var(--tp-page);
}

.placeholder {
  display: grid;
  place-items: center;
  align-content: center;
  gap: 6px;
  height: 100%;
  color: var(--tp-text-muted);
  font-size: 12px;
}

/* note / goods */
.gallery {
  position: relative;
  flex: none;
  max-height: 62%;
  background: var(--tp-media);
}

.gallery img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.dots {
  position: absolute;
  bottom: 8px;
  left: 0;
  right: 0;
  display: flex;
  justify-content: center;
  gap: 4px;
}

.dots button {
  width: 6px;
  height: 6px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: color-mix(in srgb, var(--tp-surface) 55%, transparent);
  cursor: pointer;
}

.dots button.on {
  background: var(--tp-surface);
}

.body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 12px 14px;
  background: var(--tp-surface);
}

.n-title {
  margin: 0 0 6px;
  font-size: 15px;
  line-height: 1.4;
}

.n-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.tags {
  margin: 8px 0 0;
  color: var(--tp-info);
  font-size: 13px;
  word-break: break-word;
}

.price {
  margin: 0 0 6px;
  color: var(--tp-error);
  font-size: 13px;
}

.price b {
  font-size: 22px;
}

.bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-top: 1px solid var(--tp-border);
  background: var(--tp-surface);
  font-size: 12px;
  color: var(--tp-text-muted);
}

.icons {
  display: inline-flex;
  gap: 12px;
}

.want {
  padding: 4px 12px;
  border-radius: 99px;
  background: var(--tp-warning);
  color: var(--tp-surface);
  font-weight: 600;
}

/* short video */
.stage {
  position: relative;
  flex: 1;
  overflow: hidden;
  background: var(--tp-media);
  color: var(--tp-on-media);
}

.stage img,
.stage video {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.stage .placeholder {
  color: color-mix(in srgb, var(--tp-on-media) 70%, transparent);
}

.rail {
  position: absolute;
  right: 10px;
  bottom: 110px;
  display: grid;
  gap: 16px;
  filter: drop-shadow(0 1px 2px color-mix(in srgb, var(--tp-media) 60%, transparent));
}

.overlay {
  position: absolute;
  left: 0;
  right: 48px;
  bottom: 0;
  padding: 40px 12px 16px;
  background: linear-gradient(transparent, color-mix(in srgb, var(--tp-media) 75%, transparent));
  font-size: 13px;
  line-height: 1.5;
}

.overlay p {
  margin: 4px 0 0;
}

.v-title {
  font-weight: 600;
}

.v-text {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  white-space: pre-wrap;
}

.overlay .tags {
  color: inherit;
  font-weight: 600;
}

.count {
  position: absolute;
  top: 12px;
  right: 12px;
  padding: 2px 8px;
  border-radius: 99px;
  background: color-mix(in srgb, var(--tp-media) 50%, transparent);
  font-size: 12px;
}
</style>
