import { useQueryClient } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'

import { useAccounts } from '@/features/accounts/api'
import { useInstanceApi, useInstances } from '@/features/instances/api'
import { reportError } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import type { BoardDeed } from '@/shared/native/board'
import { inDesktopApp, showWindow } from '@/shared/native/desktop'

import { targetOf } from './deeds'
import { useBoard } from './store'

/** Does what was chosen on the board or in the glance. An ID comes from outside, so it is looked up before it is used. */
export function useBoardDeeds() {
  const router = useRouter()
  const client = useQueryClient()
  const workspaceId = useWorkspaceId()
  const board = useBoard()
  const accounts = useAccounts()
  const windows = useInstances()
  const instances = useInstanceApi()

  const go = (name: string, query?: Record<string, string>) => {
    if (router.hasRoute(name)) void router.push({ name, params: { workspaceId: workspaceId.value }, query })
  }

  async function bringUp(id: string) {
    try {
      await instances.focus(id)
    } catch (error) {
      // What went wrong is said in our window, so that has to be seen.
      if (inDesktopApp()) await showWindow().catch(() => undefined)
      reportError(error, t('common.failed'))
      void client.invalidateQueries({ queryKey: ['instances', workspaceId.value] })
    }
  }

  return (what: BoardDeed) => {
    const target = targetOf(what)
    switch (target?.kind) {
      case 'edit':
        return go('settings-board')
      case 'fold':
        return board.set('shape', board.look.shape === 'pill' ? 'board' : 'pill')
      case 'on':
      case 'off':
        return board.set('on', target.kind === 'on')
      case 'page':
        return go(target.route)
      case 'account': {
        const account = accounts.byId.value.get(target.id)
        return go('accounts', account ? { id: account.id } : undefined)
      }
      case 'window':
        if (windows.data.value?.some((w) => w.id === target.id && w.mine)) void bringUp(target.id)
    }
  }
}
