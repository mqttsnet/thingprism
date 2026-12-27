<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import PageHead from '@/shared/ui/PageHead.vue'

import OperationLog from '../components/OperationLog.vue'
</script>

<template>
  <PageHead :title="t('audit.title')" :description="t('audit.hint')" />
  <OperationLog />
</template>
