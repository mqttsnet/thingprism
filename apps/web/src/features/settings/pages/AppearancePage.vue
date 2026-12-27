<script setup lang="ts">
import { computed } from 'vue'

import { useLook } from '@/app/look'
import { LOOK_OPTIONS, type Look } from '@/app/look/options'
import { usePhone } from '@/app/phone/platform'
import { ACCENTS, wallpaperOf } from '@/app/theme'
import { t } from '@/shared/i18n/text'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import ChoiceGroup from '../components/ChoiceGroup.vue'
import ThemePreview from '../components/ThemePreview.vue'

/** 外观: theme, colours, layout and effects. Every choice shows at once and is kept on this device. */
const store = useLook()
const phone = usePhone()

/** One option as a model for its control. */
function option<K extends keyof Look>(key: K) {
  return computed({ get: (): Look[K] => store.look[key], set: (value) => value !== null && store.set(key, value) })
}
/** Its values with their names, in order. */
function named<K extends 'theme' | 'accent' | 'tone' | 'rail' | 'density' | 'corners' | 'motion'>(key: K) {
  return (LOOK_OPTIONS[key] as unknown as readonly Look[K][]).map((value) => ({ value, label: t(`look.${key}.${value}`) }))
}

const theme = option('theme')
const accent = option('accent')
const tone = option('tone')
const rail = option('rail')
const density = option('density')
const corners = option('corners')
const size = option('size')
const motion = option('motion')
const sizes = computed(() => LOOK_OPTIONS.size.map((value) => ({ value, label: t(`look.size.s${value}`) })))

function reset() {
  const before = store.reset()
  toastDone(t('look.restored'), { label: t('common.undo'), run: () => store.restore(before) })
}
</script>

<template>
  <PageHead :title="t('look.title')">
    <UiButton v-if="!store.isDefault" kind="link" @click="reset">{{ t('look.reset') }}</UiButton>
  </PageHead>
  <div class="tp-scroll">
    <div class="page">
      <h2 class="tp-heading">{{ t('look.groups.theme') }}</h2>
      <ChoiceGroup v-slot="{ option: choice }" v-model="theme" :options="named('theme')" :label="t('look.groups.theme')" named class="themes">
        <ThemePreview :theme="choice.value" :accent="store.look.accent" />
      </ChoiceGroup>

      <h2 class="tp-heading">{{ t('look.groups.color') }}</h2>
      <SettingRow :title="t('look.accentTitle')" :description="t('look.accentHint')">
        <ChoiceGroup v-slot="{ option: choice }" v-model="accent" :options="named('accent')" :label="t('look.accentTitle')">
          <span class="swatch" :style="{ background: ACCENTS[choice.value][store.dark ? 'dark' : 'light'].primary }" />
        </ChoiceGroup>
      </SettingRow>
      <SettingRow :title="t('look.toneTitle')" :description="t('look.toneHint')">
        <ChoiceGroup v-slot="{ option: choice }" v-model="tone" :options="named('tone')" :label="t('look.toneTitle')">
          <span class="tint" :style="{ background: wallpaperOf(choice.value, store.dark) }" />
        </ChoiceGroup>
      </SettingRow>

      <h2 class="tp-heading">{{ t('look.groups.layout') }}</h2>
      <SettingRow v-if="!phone" :title="t('look.railTitle')">
        <ChoiceGroup v-slot="{ option: choice }" v-model="rail" :options="named('rail')" :label="t('look.railTitle')" named class="rails">
          <span class="rail" :class="choice.value"><i /><i /><i /></span>
        </ChoiceGroup>
      </SettingRow>
      <SettingRow :title="t('look.densityTitle')">
        <Segmented v-model="density" :options="named('density')" :label="t('look.densityTitle')" />
      </SettingRow>
      <SettingRow :title="t('look.cornersTitle')">
        <Segmented v-model="corners" :options="named('corners')" :label="t('look.cornersTitle')" />
      </SettingRow>
      <SettingRow v-if="!phone" :title="t('look.sizeTitle')">
        <Segmented v-model="size" :options="sizes" :label="t('look.sizeTitle')" />
      </SettingRow>

      <SettingRow v-if="!phone" :title="t('look.quotaBarTitle')" :description="t('look.quotaBarHint')">
        <UiSwitch :model-value="store.look.quotaBar" :label="t('look.quotaBarTitle')" @update:model-value="(on) => store.set('quotaBar', on)" />
      </SettingRow>

      <h2 class="tp-heading">{{ t('look.groups.effects') }}</h2>
      <SettingRow :title="t('look.glassTitle')" :description="t('look.glassHint')">
        <UiSwitch :model-value="store.look.glass" :label="t('look.glassTitle')" @update:model-value="(on) => store.set('glass', on)" />
      </SettingRow>
      <SettingRow :title="t('look.motionTitle')">
        <Segmented v-model="motion" :options="named('motion')" :label="t('look.motionTitle')" />
      </SettingRow>
      <p class="tp-sub note">{{ t('look.note') }}</p>
    </div>
  </div>
</template>

<style scoped>
.page {
  max-width: 640px;
  padding: 2px 6px 0 4px;
}

h2 {
  margin: 24px 0 10px;
}

h2:first-child {
  margin-top: 4px;
}

.themes {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
}

.themes :deep(.drawing) {
  border-radius: var(--tp-radius-card);
  outline-offset: 3px;
}

.swatch,
.tint {
  height: 28px;
  border: 1px solid color-mix(in srgb, var(--tp-text) 12%, transparent);
}

.swatch {
  width: 28px;
  border-radius: 50%;
}

:deep(.drawing:has(> .swatch)) {
  border-radius: 50%;
}

.tint {
  width: 40px;
  border-radius: var(--tp-radius-m);
}

.rails :deep(button) {
  width: 72px;
}

.rails :deep(.drawing) {
  width: 58px;
}

.rail {
  --rail: 18px;
  --line: 7px;

  display: grid;
  gap: 5px;
  align-content: center;
  height: 40px;
  padding-left: 7px;
  border-radius: var(--tp-radius-m);
  background: linear-gradient(90deg, var(--tp-soft-strong) var(--rail), var(--tp-soft) var(--rail));
}

.wide {
  --rail: 32px;
  --line: 19px;
}

.slim {
  --rail: 12px;
  --line: 4px;

  padding-left: 4px;
}

.rail i {
  width: var(--line);
  height: 4px;
  border-radius: var(--tp-radius-xs);
  background: var(--tp-text-faint);
}

.note {
  margin-top: 18px;
}
</style>
