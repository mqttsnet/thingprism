import type { Node as PMNode } from '@tiptap/pm/model'
import type { Editor } from '@tiptap/vue-3'
import { shallowRef, type ShallowRef } from 'vue'

import type { Selection, Suggestion } from '@/features/ai/api'
import type { AssistantBridge, Located } from '@/features/ai/bridge'

import type { DraftSync } from './useDraftSync'

const MAX_SELECTION = 8000

/**
 * Connects the open editor to the assistant panel. Selections sent to the assistant are followed
 * through later edits (ProseMirror position mapping), so a suggestion lands on the text it was
 * made for even if other parts changed meanwhile. Applying one records a revision before and
 * after through the normal save path (``ai_before`` / ``ai_accept``).
 */
export function useAssistantBridge(
  editor: ShallowRef<Editor | undefined>,
  sync: DraftSync,
  documentId: string,
): { bridge: AssistantBridge; attach: (editor: Editor) => void } {
  const selection = shallowRef<Selection | null>(null)
  const tracked = new Map<string, { from: number; to: number }>()

  function read(doc: PMNode, from: number, to: number): string {
    return doc.textBetween(from, to, '\n', ' ')
  }

  function current(ed: Editor): Selection | null {
    const { from, to, empty, $from, $to } = ed.state.selection
    if (empty) return null
    const text = read(ed.state.doc, from, to)
    if (!text.trim() || text.length > MAX_SELECTION) return null
    return { start: from, end: to, text, inline: $from.sameParent($to) && $from.parent.isTextblock }
  }

  function attach(ed: Editor) {
    const update = () => (selection.value = current(ed))
    ed.on('selectionUpdate', update)
    ed.on('update', update)
    ed.on('transaction', ({ transaction }) => {
      if (!transaction.docChanged) return
      for (const [key, range] of tracked) {
        tracked.set(key, { from: transaction.mapping.map(range.from, 1), to: transaction.mapping.map(range.to, -1) })
      }
    })
  }

  /** The only place in the document where ``text`` occurs inside one paragraph, if there is one. */
  function find(doc: PMNode, text: string): Located | null {
    if (!text || text.includes('\n')) return null
    const hits: Located[] = []
    doc.descendants((node, pos) => {
      if (!node.isTextblock) return true
      const pieces: { at: number; pos: number }[] = []
      let joined = ''
      node.forEach((child, offset) => {
        if (!child.isText) return
        pieces.push({ at: joined.length, pos: pos + 1 + offset })
        joined += child.text
      })
      const position = (index: number) => {
        const piece = [...pieces].reverse().find((p) => p.at <= index)!
        return piece.pos + index - piece.at
      }
      for (let index = joined.indexOf(text); index >= 0; index = joined.indexOf(text, index + 1)) {
        const from = position(index)
        const to = position(index + text.length - 1) + 1
        hits.push({ from, to, text: read(doc, from, to) })
      }
      return false
    })
    return hits.length === 1 ? hits[0]! : null
  }

  const bridge: AssistantBridge = {
    documentId,
    selection,

    async prepare() {
      await sync.flush()
      if (sync.conflict.value || sync.status.value === 'offline' || sync.status.value === 'error') return null
      return sync.version.value
    },

    track(key, picked) {
      tracked.set(key, { from: picked.start, to: picked.end })
    },

    locate(suggestion: Suggestion, key: string) {
      const ed = editor.value
      if (!ed || !suggestion.selection) return null
      const doc = ed.state.doc
      const range = tracked.get(key)
      if (range && range.to > range.from) return { from: range.from, to: range.to, text: read(doc, range.from, range.to) }
      const { start, end } = suggestion.selection
      if (!range && end <= doc.content.size && read(doc, start, end) === suggestion.original) {
        return { from: start, to: end, text: suggestion.original }
      }
      return find(doc, suggestion.original)
    },

    async apply(suggestion, at) {
      const ed = editor.value
      if (!ed) return '编辑器还没有准备好'
      if (suggestion.kind === 'replace' && !at) return '找不到要替换的文字'
      if ((await sync.commit('ai_before')) === 'failed' || !sync.headRevisionId.value) {
        return sync.errorMessage.value || '没能记下采纳前的修订，正文没有改动。请稍后重试'
      }
      const before = sync.headRevisionId.value
      const fragment = suggestion.fragment as never
      if (suggestion.kind === 'replace') ed.chain().insertContentAt({ from: at!.from, to: at!.to }, fragment).run()
      else if (ed.isEmpty) ed.commands.setContent({ type: 'doc', content: suggestion.fragment } as never)
      else ed.chain().insertContentAt(ed.state.doc.content.size, fragment).run()
      sync.touch()
      if ((await sync.commit('ai_accept')) === 'failed' || !sync.headRevisionId.value) {
        return `建议已放进正文，但保存修订失败：${sync.errorMessage.value || '网络中断'}。恢复连接后会自动同步`
      }
      return { before, after: sync.headRevisionId.value }
    },

    replace(draft) {
      tracked.clear()
      sync.replace(draft)
    },

    draftVersion: () => sync.version.value,
  }
  return { bridge, attach }
}
