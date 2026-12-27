<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import StatusDot from '@/shared/ui/StatusDot.vue'

import type { ToolkitItem } from '../api'
import { TONES } from '../kinds'

/** How an entry is; a skill or a rule that is fine has nothing to say. */
const props = defineProps<{ item: ToolkitItem }>()
const { providerName } = useVendors()

const text = computed(() => {
  const { item } = props
  if (item.status === 'differs') return t('toolkit.differs', { tool: providerName(item.differs_in) })
  if (item.status !== 'ok') return t(`toolkit.status.${item.status}`)
  return item.kind === 'mcp' ? t('toolkit.toolCount', { count: item.tools.filter((tool) => tool.enabled).length }) : ''
})
</script>

<template>
  <span v-if="text" class="state" :title="reasonText(item.status_reason) || undefined"><StatusDot :tone="TONES[item.status]" />{{ text }}</span>
</template>

<style scoped>
.state {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}
</style>
