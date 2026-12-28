import { useQueryClient } from '@tanstack/vue-query'
import { computed, defineComponent, onScopeDispose, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useGateway, useGatewayApps } from '@/features/gateway/api'
import { useInstanceApi, useInstances } from '@/features/instances/api'
import { useLaunch } from '@/features/instances/useLaunch'
import { bindingOf, sameBinding } from '@/features/instances/windowForm'
import { useTodo } from '@/features/notifications/todo'
import { useTodoActions } from '@/features/notifications/useTodoActions'
import { usePools } from '@/features/pools/api'
import { reportError } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { onTray, showWindow, tray } from '@/shared/native/desktop'

import { trayContent, trayTarget } from './menu'

/**
 * Keeps the tray's menu right as long as the frame is there, and does what is chosen in it. The window may
 * be hidden then: it comes up only when there is something to answer or to read in it.
 */
export default defineComponent({
  props: { workspaceId: { type: String, required: true } },
  setup(props) {
    const client = useQueryClient()
    const todo = useTodo(() => props.workspaceId)
    const windows = useInstances()
    const accounts = useAccounts()
    const pools = usePools()
    const gateway = useGateway()
    const apps = useGatewayApps(60_000)
    const api = useInstanceApi()
    const todos = useTodoActions()
    const { launchPool } = useLaunch()

    const content = computed(() => {
      // Half of the facts would make a menu that changes under the pointer a moment later.
      if (!windows.data.value || !accounts.data.value || !pools.data.value) return null
      return trayContent({
        todos: todo.items.value,
        windows: windows.data.value,
        accounts: accounts.byId.value,
        pools: pools.data.value,
        // It is on from the beginning; quitting matters once an app really uses it.
        gateway: !!gateway.data.value?.enabled && !!apps.data.value?.some((app) => app.connected),
      })
    })
    watch(
      () => JSON.stringify(content.value),
      () => content.value && void tray.fill(content.value).catch(() => undefined),
      { immediate: true },
    )

    /** What fails is said in the window, so that has to be there. */
    async function quietly(work: () => Promise<unknown>): Promise<void> {
      try {
        await work()
      } catch (error) {
        await showWindow()
        reportError(error, t('common.failed'))
      }
    }

    async function choose(row: string): Promise<void> {
      const target = trayTarget(row)
      if (target?.kind === 'window') return quietly(() => api.focus(target.id))
      if (target?.kind === 'todo') {
        const item = todo.items.value.find((i) => i.id === target.id)
        if (item?.action === 'approve' && item.refs.instance_id) return quietly(() => api.focus(item.refs.instance_id!))
        await showWindow()
        if (item) await todos.run(item)
      }
      if (target?.kind === 'pool') {
        const pool = pools.data.value?.find((p) => p.id === target.id)
        const waiting = windows.data.value?.find(
          (w) => w.mine && w.state === 'stopped' && sameBinding(bindingOf(w), { kind: 'pool', id: target.id }),
        )
        if (pool?.next_account_id && waiting) return quietly(() => api.start(waiting.id))
        await showWindow()
        if (pool) await launchPool(pool)
      }
    }

    onScopeDispose(
      onTray({
        opened: () => {
          for (const key of ['todo', 'instances', 'accounts', 'pools']) void client.invalidateQueries({ queryKey: [key, props.workspaceId] })
        },
        chosen: (row) => void choose(row),
      }),
    )
    return () => null
  },
})
