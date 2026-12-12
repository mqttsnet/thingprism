<script setup lang="ts">
import { useWorkspace } from '@/app/useWorkspace'

import AnnouncementManager from '../components/AnnouncementManager.vue'

/** 设置 → 系统公告: what a super admin tells every user on this server. */
const { workspaceId } = useWorkspace()
</script>

<template>
  <AnnouncementManager scope="system" :workspace-id="workspaceId" />
</template>
