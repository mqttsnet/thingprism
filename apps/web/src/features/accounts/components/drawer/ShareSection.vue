<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { Account } from '../../api'
import { useAccountActions } from '../../useAccountActions'

/** What the account has in common with others of the same tool on its computer. */
const props = defineProps<{ account: Account; editable: boolean }>()
const actions = useAccountActions()

const PARTS = [
  { key: 'skills', label: 'accounts.drawer.shareSkills' },
  { key: 'mcp', label: 'accounts.drawer.shareMcp' },
  { key: 'history', label: 'accounts.drawer.shareHistory' },
] as const

const set = (key: (typeof PARTS)[number]['key'], on: boolean) => actions.change(props.account, { share: { ...props.account.share, [key]: on } })
</script>

<template>
  <DrawerSection :title="t('accounts.drawer.share')">
    <SettingRow v-for="part in PARTS" :key="part.key" :title="t(part.label)" dense>
      <UiSwitch :model-value="account.share[part.key]" :label="t(part.label)" :disabled="!editable" @update:model-value="(on) => set(part.key, on)" />
    </SettingRow>
  </DrawerSection>
</template>
