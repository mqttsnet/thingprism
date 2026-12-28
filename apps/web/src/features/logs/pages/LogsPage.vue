<script setup lang="ts">
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import OperationLog from '@/features/audit/components/OperationLog.vue'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import LogSettingsSheet from '../components/LogSettingsSheet.vue'
import RunLog from '../components/RunLog.vue'
import TechnicalLog from '../components/TechnicalLog.vue'
import TraceDrawer from '../components/TraceDrawer.vue'
import { tabsFor, type Tab } from '../tabs'
import { useLogActions } from '../useLogActions'

/** 日志: what happened (运行), who did what (操作记录), and the programs' own lines (技术日志). */
const { isAdmin } = useWorkspace()
const session = useSession()
const now = useNow()
const { exportLogs } = useLogActions()

const query = useQueryParam<Tab>('tab')
const trace = useQueryParam('trace')
const tabs = computed(() => tabsFor(isAdmin.value, session.user?.platform_role))
const tab = computed<Tab>({
  get: () => tabs.value.find((x) => x === query.value) ?? 'run',
  set: (value) => (query.value = value === 'run' ? null : value),
})
const configuring = ref(false)
</script>

<template>
  <PageHead :title="t('nav.logs')">
    <Segmented v-if="tabs.length > 1" v-model="tab" :label="t('nav.logs')" :options="tabs.map((value) => ({ value, label: t(`logs.tab.${value}`) }))" />
    <template v-if="isAdmin">
      <IconButton icon="sliders" :label="t('logs.settings')" @click="configuring = true" />
      <UiButton icon="up2" @click="exportLogs">{{ t('logs.export') }}</UiButton>
    </template>
  </PageHead>
  <RunLog v-if="tab === 'run'" :now="now" :current="trace" @open="(id) => (trace = trace === id ? null : id || null)" />
  <OperationLog v-else-if="tab === 'operations'" />
  <TechnicalLog v-else />
  <TraceDrawer v-model:trace-id="trace" />
  <LogSettingsSheet v-model:open="configuring" />
</template>
