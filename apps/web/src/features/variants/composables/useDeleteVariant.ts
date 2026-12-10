import { useQueryClient } from '@tanstack/vue-query'
import { useMessage } from 'naive-ui'
import { toValue, type MaybeRefOrGetter } from 'vue'

import { ApiError } from '@/shared/api/client'

import { deleteVariant } from '../api'

/** The text every place that deletes a platform version asks the user to confirm. */
export const DELETE_CONFIRM = '平台稿和它的修订历史会一起删除，母稿不受影响；已经发出的发布记录会保留。'

/**
 * Deleting a platform version, from the work's page, the 平台稿 list or its editor. The server
 * refuses while publications of it are still to finish, and its message says what to do.
 */
export function useDeleteVariant(workspaceId: MaybeRefOrGetter<string>) {
  const message = useMessage()
  const queryClient = useQueryClient()

  /**
   * Resolves whether the version is gone. ``deleted`` runs before the lists are refreshed, so an
   * open editor can stop saving and leave before its page finds the version missing.
   */
  async function remove(workId: string, documentId: string, deleted?: () => unknown): Promise<boolean> {
    const ws = toValue(workspaceId)
    try {
      await deleteVariant(ws, documentId)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : '删除失败，请检查网络后再试', { duration: 8000 })
      return false
    }
    await deleted?.()
    message.success('已删除平台稿')
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['work', ws, workId] }),
      queryClient.invalidateQueries({ queryKey: ['variants', ws] }),
    ])
    return true
  }

  return { remove }
}
