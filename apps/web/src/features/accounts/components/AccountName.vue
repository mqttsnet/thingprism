<script setup lang="ts">
import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import Tile from '@/shared/ui/Tile.vue'

import { useAccounts, type Account } from '../api'
import { accountHint } from '../state'
import { useVendors } from '../vendors'

/** Who an account is, in lists: its vendor's logo, its name and tags, and its e-mail or key. */
defineProps<{ account: Account; /** Without the word 默认 and the tags. */ plain?: boolean }>()
const preferences = usePreferences()
const { shared } = useAccounts()
const { vendorIcon } = useVendors()
</script>

<template>
  <span class="account">
    <Tile :icon="vendorIcon(account.vendor_id)" />
    <span class="words">
      <span class="line">
        <b class="tp-ellipsis">{{ account.name }}</b>
        <template v-if="!plain">
          <span v-if="account.is_default" class="tp-tag spare">{{ t('common.default') }}</span>
          <span v-for="tag in account.tags" :key="tag" class="tp-tag spare">{{ tag }}</span>
        </template>
      </span>
      <span class="tp-sub tp-ellipsis">{{ accountHint(account, preferences.hideEmails, shared) }}</span>
    </span>
  </span>
</template>

<style scoped>
/* The name comes first when there is little room. */
@container page (max-width: 52rem) {
  .spare {
    display: none;
  }
}

.account {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.words {
  display: grid;
  min-width: 0;
}

.line {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

b {
  font-weight: 600;
}
</style>
