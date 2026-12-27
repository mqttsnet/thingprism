<script setup lang="ts">
import { computed } from 'vue'

import type { Device } from '@/features/devices/api'
import { useMembers } from '@/features/team/api'
import { t } from '@/shared/i18n/text'

/** Who sees the same: on a shared computer everybody who may use it, also what was there before they came. */
const props = defineProps<{ workspaceId: string; device: Device | undefined }>()
const members = useMembers(() => props.workspaceId)
const shared = computed(() => props.device?.access === 'workspace' && (members.data.value?.length ?? 0) > 1)
</script>

<template>
  <p class="tp-sub">{{ t(shared ? 'terminal.notKeptShared' : 'terminal.notKept') }}</p>
</template>
