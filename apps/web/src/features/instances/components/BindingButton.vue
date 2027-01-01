<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { leftText } from '@/features/accounts/quota'
import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { Instance } from '../api'
import { useWindowForm } from '../windowForm'

/** What a window runs with, whom that is right now, and the way to change it. */
const props = defineProps<{ window: Instance; editable: boolean }>()
const accounts = useAccounts()
const pools = usePools()
const form = useWindowForm()

const pool = computed(() => (props.window.pool_id ? pools.byId.value.get(props.window.pool_id) : undefined))
/** The gateway chooses a key for every request, so there is nobody it uses now. */
const loginId = computed(() => (props.window.via === 'gateway' ? null : (props.window.active_account_id ?? props.window.account_id ?? pool.value?.next_account_id)))
const account = computed(() => (loginId.value ? accounts.byId.value.get(loginId.value) : undefined))
const left = computed(() => {
  const login = account.value?.logins.find((l) => l.account_id === loginId.value)
  return login ? leftText({ quota: login.quota }) : ''
})
const name = computed(() => (props.window.pool_id ? pool.value?.name : account.value?.name) ?? t('windows.unbound'))
const detail = computed(() =>
  props.window.via === 'login'
    ? [pool.value && account.value && t('windows.usesNow', { name: account.value.name }), left.value].filter(Boolean).join(' · ')
    : (props.window.model ?? t(props.window.via === 'key' ? 'windows.viaKey' : 'windows.viaGateway')),
)
</script>

<template>
  <button type="button" class="binding" :disabled="!editable" :title="editable ? t('windows.changeAccount') : undefined" @click.stop="form.switching = window.id">
    <Icon :name="window.via === 'key' ? 'key' : window.pool_id ? 'pool' : 'users'" :size="16" />
    <span class="words">
      <b class="tp-ellipsis">{{ name }}</b>
      <span class="tp-sub tp-ellipsis">{{ detail }}</span>
    </span>
    <Icon v-if="editable" name="swap" :size="15" class="tp-muted" />
  </button>
</template>

<style scoped>
.binding {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 160px;
  max-width: 230px;
  min-height: 44px;
  padding: 4px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  text-align: left;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

.binding:not(:disabled):hover {
  background: var(--tp-soft-strong);
}

.binding:not(:disabled):active {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}
</style>
