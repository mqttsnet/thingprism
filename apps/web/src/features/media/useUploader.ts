import { useQueryClient } from '@tanstack/vue-query'
import { useMessage } from 'naive-ui'
import { ref, toValue, type MaybeRefOrGetter } from 'vue'

import { ApiError } from '@/shared/api/client'

import { uploadAsset, type Asset } from './api'

/** Upload files one after another, report failures per file, and refresh asset lists afterwards. */
export function useUploader(workspaceId: MaybeRefOrGetter<string>) {
  const message = useMessage()
  const queryClient = useQueryClient()
  const uploading = ref(0)

  async function upload(files: Iterable<File>): Promise<Asset[]> {
    const uploaded: Asset[] = []
    for (const file of files) {
      uploading.value += 1
      try {
        uploaded.push(await uploadAsset(toValue(workspaceId), file))
      } catch (error) {
        const reason = error instanceof ApiError ? error.message : '网络连接中断'
        message.error(`「${file.name}」上传失败：${reason}`)
      } finally {
        uploading.value -= 1
      }
    }
    if (uploaded.length) await queryClient.invalidateQueries({ queryKey: ['assets', toValue(workspaceId)] })
    return uploaded
  }

  return { upload, uploading }
}
