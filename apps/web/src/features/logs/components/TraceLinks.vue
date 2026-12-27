<script setup lang="ts">
import { onScopeDispose } from 'vue'
import { useRouter } from 'vue-router'

import { onOpenTrace } from '@/shared/api/attempt'

/** 「查看日志」 on an error message leads here (shared/api/attempt.ts). Shows nothing itself. */
const props = defineProps<{ workspaceId: string }>()
const router = useRouter()

onOpenTrace((trace) => void router.push({ name: 'settings-logs', params: { workspaceId: props.workspaceId }, query: { trace } }))
onScopeDispose(() => onOpenTrace(undefined))
</script>

<template><span hidden /></template>
