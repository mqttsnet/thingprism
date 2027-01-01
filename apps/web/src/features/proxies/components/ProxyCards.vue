<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import { CardGrid } from '@/shared/ui/card'

import type { Proxy } from '../api'
import { useProxyCard } from '../useProxyCard'

/** The same proxies as cards. */
const props = defineProps<{
  proxies: readonly Proxy[]
  now: Date
  current: string | null
  defaultProxyId?: string | null
  checking: boolean
  editable: boolean
}>()
const selected = defineModel<ReadonlySet<string>>('selected', { required: true })
const emit = defineEmits<{ open: [id: string]; assign: [proxy: Proxy] }>()

const card = useProxyCard(() => ({ ...props, assign: (proxy) => emit('assign', proxy) }))
</script>

<template>
  <CardGrid
    v-model:selected="selected"
    kind="proxy"
    :items="proxies"
    :card="card"
    :current="current"
    opens
    :select-label="editable ? (proxy) => t('proxies.select', { name: proxy.name }) : undefined"
    testid="proxy-item"
    @open="(proxy) => emit('open', proxy.id)"
  />
</template>
