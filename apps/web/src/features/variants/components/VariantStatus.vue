<script setup lang="ts">
import { NTag } from 'naive-ui'

/** Where a platform version stands: master moved on, checks failing, or ready. */
defineProps<{ behind?: boolean; errors: number; warnings: number }>()
</script>

<template>
  <span class="status">
    <NTag v-if="behind" size="small" type="warning" :bordered="false">母稿有更新</NTag>
    <NTag v-if="errors" size="small" type="error" :bordered="false">{{ errors }} 个问题</NTag>
    <NTag v-else-if="warnings" size="small" :bordered="false">{{ warnings }} 条提醒</NTag>
    <NTag v-else size="small" type="success" :bordered="false">可以发布</NTag>
  </span>
</template>

<style scoped>
.status {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}
</style>
