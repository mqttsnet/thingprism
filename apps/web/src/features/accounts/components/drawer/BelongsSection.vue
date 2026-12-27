<script setup lang="ts">
import { computed } from 'vue'

import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account } from '../../api'
import { useAccountActions } from '../../useAccountActions'

/** Which pool the account is in. */
const props = defineProps<{ account: Account; editable: boolean }>()
const actions = useAccountActions()
const pools = usePools()
const pool = computed(() => (props.account.pool_id ? pools.byId.value.get(props.account.pool_id)?.name : undefined))
</script>

<template>
  <DrawerSection :title="t('accounts.drawer.belongs')">
    <dl>
      <KeyValue :name="t('accounts.drawer.pool')">
        {{ pool ?? t('accounts.drawer.notInPool') }}
        <template v-if="editable" #action><UiButton kind="link" @click="actions.setPool([account])">{{ t('common.change') }}</UiButton></template>
      </KeyValue>
    </dl>
  </DrawerSection>
</template>
