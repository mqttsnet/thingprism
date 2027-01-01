<script setup lang="ts">
import { computed } from 'vue'

import { listText, t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account } from '../../api'
import { useAccountUses, type AccountUse } from '../../useAccountUses'
import { modeText } from '../../vendors'

/** 用在哪: what the account is signed in for, and what else its vendor has. */
const props = defineProps<{ account: Account; editable: boolean }>()
const { usesOf, moreUsesOf } = useAccountUses()

const ICONS = { work: 'run', chat: 'chat', gateway: 'gateway' }
const rows = computed(() => [
  ...usesOf(props.account).map((use) => ({ ...use, offered: false })),
  ...moreUsesOf(props.account).map((use) => ({ ...use, offered: true })),
])

function status(use: AccountUse & { offered: boolean }): string {
  if (use.offered) return t('accounts.drawer.notSignedIn')
  if (!use.ready) return t('accounts.drawer.needsSignIn')
  return use.use === 'work' ? listText(use.provider.open_modes.map((mode) => modeText(use.provider, mode))) : t('accounts.drawer.signedIn')
}

const action = (use: AccountUse) =>
  t(!use.ready ? 'accounts.drawer.signIn' : use.use === 'work' ? 'accounts.drawer.start' : 'accounts.drawer.open')
</script>

<template>
  <DrawerSection v-if="rows.length" :title="t('accounts.drawer.uses')">
    <div v-for="use in rows" :key="use.use" class="use" :class="{ offered: use.offered }">
      <Tile :icon="ICONS[use.use]" size="s" />
      <span class="words">
        <b class="tp-strong">{{ use.offered ? t(`accounts.also.${use.use}`) : t(`accounts.drawer.${use.use}`) }}</b>
        <span class="tp-sub">{{ use.provider.name }} · {{ status(use) }}</span>
      </span>
      <RowOf :name="use.provider.name"><UiButton v-if="editable" size="s" :kind="use.offered ? 'link' : undefined" @click="use.run">{{ action(use) }}</UiButton></RowOf>
    </div>
  </DrawerSection>
</template>

<style scoped>
.use {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 52px;
  border-bottom: 1px solid var(--tp-border);
}

.use:last-child {
  border-bottom: 0;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

.offered b {
  color: var(--tp-text-muted);
}

.offered :deep(.tile) {
  opacity: 0.75;
}
</style>
