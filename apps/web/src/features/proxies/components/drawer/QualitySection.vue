<script setup lang="ts">
import { computed, ref, toRef } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useQualityComparison, useQualitySources, type Proxy } from '../../api'
import { isWorrying, qualityLevel } from '../../state'

/** IP 质量: the score, what kind of address it is, what is known against it, and what other sites say. */
const props = defineProps<{ proxy: Proxy; /** Asking other sites and choosing one is for who looks after the proxies. */ editable: boolean }>()
const emit = defineEmits<{ settings: [] }>()

const sources = useQualitySources()
const comparing = ref(false)
const others = useQualityComparison(
  toRef(() => props.proxy.id),
  comparing,
)

const quality = computed(() => props.proxy.quality)
const score = computed(() => quality.value?.score ?? null)
const level = computed(() => (score.value === null ? null : qualityLevel(score.value)))
/** The site that gave the score, which need not be the chosen one. */
const nameOf = (id: string) => sources.byId.value.get(id)?.name ?? id

const kinds = computed(() => {
  const q = quality.value
  if (!q) return []
  return [
    q.type && { text: t(`proxies.quality.type.${q.type}`) },
    q.native != null && {
      text: t(q.native ? 'proxies.quality.nativeIp' : 'proxies.quality.broadcastIp'),
      title: t(q.native ? 'proxies.quality.nativeHint' : 'proxies.quality.broadcastHint'),
    },
    q.human_percent != null && { text: t('proxies.quality.human', { percent: q.human_percent }) },
  ].filter((x) => !!x)
})
/** What nobody could tell is left out, not shown as 「没有」. */
const marks = computed(() => {
  const q = quality.value
  const all = { vpn: q?.vpn, open: q?.open_proxy, tor: q?.tor, abuse: q?.abuse }
  return Object.entries(all).flatMap(([key, found]) => (found == null ? [] : [{ key, found }]))
})
const compared = computed(() => (others.data.value ?? []).filter((q) => q.source !== quality.value?.source))

function openPage() {
  const chosen = sources.byId.value.get(props.proxy.quality_source ?? '') ?? sources.data.value?.find((s) => s.is_default)
  const ip = props.proxy.exit?.ip
  if (chosen && ip) openExternal(chosen.page_url.replace('{ip}', encodeURIComponent(ip)))
}
</script>

<template>
  <DrawerSection :title="t('proxies.quality.title')">
    <template #action>
      <UiButton v-if="editable" kind="link" @click="emit('settings')">{{ quality ? t('proxies.quality.from', { source: nameOf(quality.source) }) : t('proxies.quality.choose') }}</UiButton>
    </template>
    <template v-if="level && score !== null">
      <p class="score">
        <b :class="{ 'tp-warn': isWorrying(level) }">{{ score }}</b>
        <span class="tp-sub">{{ t(`proxies.quality.level.${level}`) }}</span>
      </p>
      <div class="scale" role="img" :aria-label="t('proxies.quality.outOf', { score })"><i :style="{ left: `${score}%` }" /></div>
      <p class="tp-sub ends">
        <span>0 {{ t('proxies.quality.level.risky') }}</span>
        <span>100 {{ t('proxies.quality.level.clean') }}</span>
      </p>
    </template>
    <p v-if="quality?.reason || !level" class="tp-sub why">{{ reasonText(quality?.reason) || t('proxies.quality.none') }}</p>

    <p v-if="kinds.length" class="kinds">
      <span v-for="kind in kinds" :key="kind.text" class="tp-tag" :title="kind.title">{{ kind.text }}</span>
    </p>
    <div v-if="marks.length" class="marks">
      <div v-for="mark in marks" :key="mark.key">
        <span>{{ t(`proxies.quality.mark.${mark.key}`) }}</span>
        <b :class="{ 'tp-warn': mark.found }">{{ t(mark.found ? 'proxies.quality.found' : 'proxies.quality.notFound') }}</b>
      </div>
    </div>

    <template v-if="comparing">
      <p v-if="others.isPending.value" class="tp-sub why">{{ t('proxies.quality.asking') }}</p>
      <dl v-else>
        <KeyValue v-for="q in compared" :key="q.source" :name="nameOf(q.source)">
          <template v-if="q.score != null">{{ q.score }} <span class="tp-sub">{{ t(`proxies.quality.level.${qualityLevel(q.score)}`) }}</span></template>
          <span v-else class="tp-sub">{{ reasonText(q.reason) || t('common.unknown') }}</span>
        </KeyValue>
      </dl>
      <p class="tp-sub why">{{ t('proxies.quality.compareHint') }}</p>
    </template>
    <div v-if="editable" class="more">
      <UiButton kind="link" @click="comparing = !comparing">{{ t(comparing ? 'proxies.quality.less' : 'proxies.quality.compare') }}</UiButton>
      <UiButton v-if="proxy.exit?.ip" kind="link" @click="openPage">{{ t('proxies.quality.page') }}</UiButton>
    </div>
  </DrawerSection>
</template>

<style scoped>
.score {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.score b {
  font-size: 32px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

.scale {
  position: relative;
  height: 8px;
  margin: 8px 0 6px;
  border-radius: 999px;
  background: var(--tp-quality-scale);
}

.scale i {
  position: absolute;
  top: -4px;
  width: 4px;
  height: 16px;
  margin-left: -2px;
  border-radius: 999px;
  background: var(--tp-text);
  box-shadow: 0 0 0 2px var(--tp-surface);
  transition: left var(--tp-spring-time) var(--tp-spring);
}

.ends {
  display: flex;
  justify-content: space-between;
}

.why {
  margin-top: 8px;
}

.kinds {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 12px 0 4px;
}

.marks {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}

.marks div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font-size: 13px;
}

.marks b {
  font-weight: 500;
}

.more {
  display: flex;
  gap: 16px;
  margin-top: 10px;
}
</style>
