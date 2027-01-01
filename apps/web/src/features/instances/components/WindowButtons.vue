<script setup lang="ts">
import { computed, watch } from 'vue'

import { endedSince } from '@/features/devices/cliTools'
import { useSayEnded } from '@/features/devices/packageEnd'
import { useSaidSomething } from '@/features/terminal/lastWords'
import { useTerminal } from '@/features/terminal/useTerminal'
import { traceLog } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Instance } from '../api'
import { isBusy, isOpen } from '../state'
import { useWindowActions } from '../useWindowActions'
import { useWindowForm } from '../windowForm'

/** Start or show and stop; or the step that solves what is in the way. The rest is in the menu. */
const props = defineProps<{ window: Instance }>()
const actions = useWindowActions()
const form = useWindowForm()
const terminal = useTerminal()
const workspaceId = useWorkspaceId()
const said = useSaidSomething(() => workspaceId.value, () => props.window)

const open = computed(() => isOpen(props.window))
const log = computed(() => (props.window.state === 'failed' ? traceLog(props.window.trace_id) : undefined))
const updating = computed(() => actions.updating(props.window))
const sayEnded = useSayEnded()
watch(
  () => (props.window.fix === 'tool_update' ? actions.computerOf(props.window)?.packages : undefined),
  (now, then) => {
    for (const ended of endedSince(then ?? [], now ?? [])) if (ended.provider === props.window.provider) sayEnded(ended)
  },
)
const menu = computed<MenuAction[]>(() => [
  { key: 'edit', icon: 'sliders', label: t('windows.action.edit'), run: () => form.edit(props.window) },
  ...(props.window.temporary ? [{ key: 'keep', icon: 'folder', label: t('windows.temporary.keep'), run: () => void actions.keep(props.window) }] : []),
  { key: 'copy', icon: 'copy', label: t('windows.action.duplicate'), run: () => void actions.duplicate(props.window) },
  { key: 'remove', icon: 'trash', label: t('windows.action.remove'), run: () => actions.remove(props.window) },
])
</script>

<template>
  <div class="buttons" @click.stop>
    <RowOf :name="window.name">
      <template v-if="open">
        <IconButton v-if="window.screen" icon="run" :label="t('terminal.look')" accent @click="terminal.open(window)" />
        <IconButton icon="open" :label="t('windows.action.show')" :accent="!window.screen" @click="actions.focus(window)" />
        <IconButton icon="stop" :label="t('windows.action.stop')" @click="actions.stop(window)" />
      </template>
      <template v-else-if="window.state === 'failed'">
        <IconButton v-if="said" icon="run" :label="t('terminal.lastWords')" @click="terminal.open(window)" />
        <UiButton v-if="log" kind="link" size="s" @click="log()">{{ t('windows.log') }}</UiButton>
        <UiButton size="s" :loading="updating" @click="actions.fix(window)">{{ t(`windows.fix.${actions.step(window)}`) }}</UiButton>
      </template>
      <IconButton v-else-if="window.state === 'stopped'" icon="play" :label="t('windows.action.start')" accent @click="actions.start(window)" />
      <ActionMenu v-if="!isBusy(window)" :actions="menu" :label="t('accounts.moreFor', { name: window.name })" />
    </RowOf>
  </div>
</template>

<style scoped>
.buttons {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
}
</style>
