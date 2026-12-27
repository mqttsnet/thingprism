<script setup lang="ts">
import { server } from '@/shared/api/server'
import { t } from '@/shared/i18n/text'
import { liveState } from '@/shared/live'
import StatusDot from '@/shared/ui/StatusDot.vue'

/** Says that the page may be old, because nothing comes from the server by itself just now. Requests
 *  that fail as well have a notice of their own (../updates/ServerNotice.vue). */
</script>

<template>
  <span v-if="liveState === 'lost' && server.reachable" class="tp-sub" role="status"><StatusDot tone="warn" />{{ t('shell.liveLost') }}</span>
</template>

<style scoped>
span {
  white-space: nowrap;
}
</style>
