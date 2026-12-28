<script setup lang="ts">
import { computed } from 'vue'

import { useDevices } from '@/features/devices/api'
import EnvironmentEntry from '@/features/environment/components/EnvironmentEntry.vue'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'

import type { Account } from '../../api'

/** What surrounds an account and stays the same for it: its space, address, zone, language, computer. */
const props = defineProps<{ account: Account; now: Date; editable: boolean }>()
const devices = useDevices()

const device = computed(() => (props.account.device_id ? devices.byId.value.get(props.account.device_id)?.name : undefined))
</script>

<template>
  <DrawerSection :title="t('accounts.drawer.environment')">
    <template #action>
      <span class="tp-sub" :class="{ 'tp-warn': account.environment_note }">
        {{ account.environment_note ? reasonText(account.environment_note) : t('accounts.drawer.unchanged') }}
      </span>
    </template>
    <EnvironmentEntry :account="account" :now="now" :editable="editable" />
    <dl>
      <KeyValue :name="t('accounts.drawer.space')">{{ t('accounts.drawer.spaceOwn') }}</KeyValue>
      <KeyValue v-if="account.identity_hint" :name="t('accounts.drawer.identity')">
        <span :title="t('accounts.drawer.identityHint')">
          <code>{{ account.identity_hint }}</code> <span class="tp-sub">{{ t('accounts.drawer.identityOfficial') }}</span>
        </span>
      </KeyValue>
      <KeyValue v-if="device" :name="t('accounts.drawer.device')">{{ device }}</KeyValue>
    </dl>
  </DrawerSection>
</template>
