import { shallowRef } from 'vue'

import type { AssistantBridge } from '@/features/ai/bridge'
import type { DraftSync } from '@/features/editor/composables/useDraftSync'

import { cleanTags } from '../post'

export interface VariantForm {
  title: string
  text: string
  fields: Record<string, unknown>
}

/**
 * Connects a platform version's form to the assistant panel. The form has no rich-text selection,
 * so the assistant works on the whole post: 「按平台改写」 proposes a new title, text and topics, and
 * 「初稿」「提纲」 add text at the end. Accepting records a revision before and after, like the editor.
 */
export function useVariantBridge(
  sync: DraftSync,
  form: VariantForm,
  documentId: string,
  platformName: () => string | null,
): AssistantBridge {
  return {
    documentId,
    selection: shallowRef(null),
    platformName,

    async prepare() {
      await sync.flush()
      if (sync.conflict.value || sync.status.value === 'offline' || sync.status.value === 'error') return null
      return sync.version.value
    },

    track() {},

    locate() {
      return null
    },

    async apply(suggestion) {
      if (suggestion.kind === 'replace') return '平台稿里不能替换选中的文字，请用「按平台改写」'
      if ((await sync.commit('ai_before')) === 'failed' || !sync.headRevisionId.value) {
        return sync.errorMessage.value || '没能记下采纳前的修订，平台稿没有改动。请稍后重试'
      }
      const before = sync.headRevisionId.value
      if (suggestion.kind === 'adapt') {
        const proposed = suggestion.fields as { title?: string; tags?: string[] }
        if (proposed.title) form.title = proposed.title
        form.text = suggestion.replacement
        if (proposed.tags?.length) form.fields = { ...form.fields, tags: cleanTags(proposed.tags) }
      } else {
        form.text = form.text.trim() ? `${form.text.replace(/\n+$/, '')}\n\n${suggestion.replacement}` : suggestion.replacement
      }
      sync.touch()
      if ((await sync.commit('ai_accept')) === 'failed' || !sync.headRevisionId.value) {
        return `建议已写入平台稿，但保存修订失败：${sync.errorMessage.value || '网络中断'}。恢复连接后会自动同步`
      }
      return { before, after: sync.headRevisionId.value }
    },

    replace(draft) {
      sync.replace(draft)
    },

    draftVersion: () => sync.version.value,
  }
}
