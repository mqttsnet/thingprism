<script setup lang="ts">
import { computed, ref } from 'vue'

import type { Account } from '@/features/accounts/api'
import { localeOf, timezoneOf } from '@/features/accounts/region'
import { useProxies } from '@/features/proxies/api'
import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'

import EnvironmentSheet from './EnvironmentSheet.vue'

/** The environment of an account in one line, for its details; opens the whole of it. */
const props = defineProps<{ account: Account; now: Date; editable: boolean }>()
const proxies = useProxies()
const open = ref(false)

const proxy = computed(() => (props.account.proxy_id ? proxies.byId.value.get(props.account.proxy_id) : undefined))
const line = computed(() => {
  const exit = proxy.value?.exit
  return `${zoneText(timezoneOf(props.account, exit).value, props.now)} · ${languageText(localeOf(props.account, exit).value)}`
})
</script>

<template>
  <button type="button" class="entry" @click="open = true">
    <Flag v-if="proxy" :country="(proxy.pending_exit ?? proxy.exit)?.country" size="l" />
    <Icon v-else name="laptop" />
    <span class="words">
      <b class="tp-ellipsis">{{ proxy?.name ?? t('environment.computerNetwork') }}</b>
      <span class="tp-sub tp-ellipsis">{{ line }}</span>
    </span>
    <Icon name="next" :size="16" />
  </button>
  <EnvironmentSheet v-model:open="open" :account="account" :editable="editable" />
</template>

<style scoped>
.entry {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  width: 100%;
  margin-top: 8px;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
  text-align: left;
  transition: background 0.16s;
}

.entry:hover {
  background: var(--tp-soft-strong);
}

.words {
  display: grid;
  min-width: 0;
}

.words b {
  font-weight: 550;
}
</style>
