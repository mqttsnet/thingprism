<script setup lang="ts">
import { computed } from 'vue'

import type { Proxy } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { placeText } from '@/features/proxies/texts'
import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'
import { useNow } from '@/shared/lib/useNow'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'

import { localeOf, timezoneOf } from '../../region'

/** The environment a new account gets with this proxy, in one line: where it comes out, zone, language. */
const props = defineProps<{ proxy: Proxy | undefined }>()
const now = useNow()

const exit = computed(() => (props.proxy ? exitOf(props.proxy) : null))
const pieces = computed(() => [
  props.proxy ? placeText(exit.value) || props.proxy.name : t('signIn.thisNetwork'),
  zoneText(timezoneOf({ timezone: null }, exit.value).value, now.value),
  languageText(localeOf({ locale: null }, exit.value).value),
])
</script>

<template>
  <p class="line tp-sub">
    <Flag v-if="exit?.country" :country="exit.country" />
    <Icon v-else name="laptop" :size="16" />
    <span v-for="piece in pieces" :key="piece">{{ piece }}</span>
  </p>
</template>

<style scoped>
.line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  margin-top: 8px;
}

span + span::before {
  margin-right: 8px;
  content: '·';
}
</style>
