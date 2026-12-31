<script setup lang="ts">
import { LINKS } from '@/app/about'
import AuthLayout from '@/app/auth/AuthLayout.vue'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import EmptyState from '@/shared/ui/EmptyState.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { appLink, openApp } from '../links'

/**
 * The link of 连接电脑, opened in a browser. The code stands behind the `#`, so it never reaches the
 * server or its log, and this page asks the server for nothing: it only leads into the app.
 */
const code = globalThis.location.hash.slice(1)
const what = code.startsWith('sync/') ? 'syncTitle' : 'pageTitle'
const app = appLink(globalThis.location.origin, code)
</script>

<template>
  <AuthLayout :title="t(`devices.connect.${what}`)" :subtitle="code ? t('devices.connect.pageHint') : undefined" :width="460">
    <EmptyState v-if="!code" icon="x" :title="t('devices.connect.noCode')" :description="t('devices.connect.noCodeHint')" />
    <template v-else>
      <UiButton kind="primary" wide icon="open" class="open" @click="openApp(app)">{{ t('devices.connect.openApp') }}</UiButton>
      <p class="tp-sub">{{ t('devices.connect.notInstalled') }}</p>
      <UiButton kind="link" icon="down2" @click="openExternal(LINKS.releases)">{{ t('devices.connect.download') }}</UiButton>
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
