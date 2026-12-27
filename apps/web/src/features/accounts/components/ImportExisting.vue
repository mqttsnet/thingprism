<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { maskEmail } from '@/shared/lib/email'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi } from '../api'
import { useVendors } from '../vendors'

/** Official tools that are signed in on this computer already; adding one leaves it as it is. */
const emit = defineEmits<{ done: [] }>()
const api = useAccountApi()
const preferences = usePreferences()
const { providerName, providerIcon } = useVendors()

const found = useQuery({ queryKey: ['existing-sign-ins'], queryFn: api.existingSignIns, gcTime: 0, retry: false })
const keyOf = (item: { device_id: string; provider: string }) => `${item.device_id}/${item.provider}`
const fresh = computed(() => (found.data.value ?? []).filter((item) => !item.account_id))
/** All new ones are taken unless somebody says otherwise. */
const left = ref<ReadonlySet<string>>(new Set())
const taken = computed(() => fresh.value.filter((item) => !left.value.has(keyOf(item))))

function toggle(key: string) {
  const next = new Set(left.value)
  if (!next.delete(key)) next.add(key)
  left.value = next
}

const busy = ref(false)
async function take() {
  busy.value = true
  let count = 0
  // One after the other: each reads the tool's own files on the computer.
  for (const { provider, device_id } of taken.value) {
    if (await attempt(api.startSignIn({ provider, device_id, method: 'existing', name: '' }), t('signIn.failed'))) count += 1
  }
  busy.value = false
  api.changed()
  if (!count) return
  toastDone(t('accounts.importing.added', { count }))
  emit('done')
}
</script>

<template>
  <AsyncState :query="found" :what="t('accounts.importing.scan')">
    <EmptyState v-if="!found.data.value?.length" icon="radar" :title="t('accounts.importing.nothing')" />
    <template v-else>
      <p class="tp-sub">{{ t('accounts.importing.found', { count: found.data.value.length }) }}</p>
      <ul>
        <li v-for="item in found.data.value" :key="keyOf(item)">
          <label>
            <input type="checkbox" :checked="!item.account_id && !left.has(keyOf(item))" :disabled="!!item.account_id" @change="toggle(keyOf(item))" />
            <Tile :icon="providerIcon(item.provider)" />
            <span class="words">
              <b class="tp-strong">{{ providerName(item.provider) }}</b>
              <span class="tp-sub">
                {{ [item.email && (preferences.hideEmails ? maskEmail(item.email) : item.email), item.plan].filter(Boolean).join(' · ') }}
              </span>
            </span>
            <span v-if="item.account_id" class="tp-sub">{{ t('accounts.importing.known') }}</span>
          </label>
        </li>
      </ul>
      <UiButton kind="primary" wide :disabled="taken.length === 0" :loading="busy" @click="take">{{ t('accounts.importing.take') }}</UiButton>
    </template>
  </AsyncState>
</template>

<style scoped>
ul {
  margin: 8px 0 16px;
}

label {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 56px;
  border-bottom: 1px solid var(--tp-border);
  cursor: pointer;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}
</style>
