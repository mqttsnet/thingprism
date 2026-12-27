<script setup lang="ts">
import { computed } from 'vue'

import AuthLayout from '@/app/auth/AuthLayout.vue'
import { t } from '@/shared/i18n/text'
import CopyRow from '@/shared/ui/CopyRow.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { appLink, joinCommand } from '../links'

/**
 * The link of 连接电脑, opened in a browser. The code stands behind the `#`, so it never reaches the
 * server or its log, and this page asks the server for nothing: it only leads into the app.
 */
const link = globalThis.location.href
const code = globalThis.location.hash.slice(1)
const app = computed(() => appLink(globalThis.location.origin, code))
const openApp = () => globalThis.location.assign(app.value)
</script>

<template>
  <AuthLayout :title="t('devices.connect.pageTitle')" :subtitle="code ? t('devices.connect.pageHint') : undefined" :width="460">
    <EmptyState v-if="!code" icon="x" :title="t('devices.connect.noCode')" :description="t('devices.connect.noCodeHint')" />
    <template v-else>
      <UiButton kind="primary" wide icon="open" class="open" @click="openApp">{{ t('devices.connect.openApp') }}</UiButton>
      <p class="tp-sub">{{ t('devices.connect.orCommand') }}</p>
      <CopyRow :name="t('devices.connect.command')" :value="joinCommand(link)" multiline />
    </template>
  </AuthLayout>
</template>

<style scoped>
.open {
  margin: 22px 0 18px;
}

p {
  margin-bottom: 8px;
}
</style>
