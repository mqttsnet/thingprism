<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import Banner from '@/shared/ui/Banner.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useConnectFlow } from '../connectFlow'

/** Tools run on a computer of one's own; without one, this is the way on. Said before anything is tried. */
const connect = useConnectFlow()
</script>

<template>
  <Banner icon="pc" data-testid="needs-computer">
    {{ t('devices.connect.first') }}
    <template #action><UiButton size="s" @click="connect.start">{{ t('devices.connect.title') }}</UiButton></template>
  </Banner>
</template>
