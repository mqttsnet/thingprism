<script setup lang="ts">
import { useWorkspace } from '@/app/useWorkspace'

import AnnouncementManager from '../components/AnnouncementManager.vue'

/** 设置 → 公告: what the workspace's admins tell its members. */
const { workspaceId } = useWorkspace()
</script>

<template>
  <AnnouncementManager scope="workspace" :workspace-id="workspaceId" />
</template>
