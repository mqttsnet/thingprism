<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'

import { t } from '../../../i18n/text'
import { countdownText } from '../../../lib/time'

/** 「47 分 18 秒后恢复」. In the last hour every second counts; before that the minute is enough. */
const props = defineProps<{ at: string }>()

const SECOND = 1000
const HOUR = 3_600_000
const now = ref(new Date())
const near = computed(() => new Date(props.at).getTime() - now.value.getTime() < HOUR)
const text = computed(() => countdownText(props.at, now.value))

let timer: ReturnType<typeof setInterval> | undefined
watch(
  near,
  (is) => {
    clearInterval(timer)
    timer = setInterval(() => (now.value = new Date()), is ? SECOND : 30 * SECOND)
  },
  { immediate: true },
)
onScopeDispose(() => clearInterval(timer))
</script>

<template>
  <span class="tp-card-note">{{ text ? t('time.fullIn', { span: text }) : t('time.fullSoon') }}</span>
</template>
