import { NodeSelection } from '@tiptap/pm/state'
import { mergeAttributes, Node, VueNodeViewRenderer, type NodeViewProps } from '@tiptap/vue-3'

import FigureView from '../components/FigureView.vue'

/** The core editor type (node views get this one, not the Vue subclass). */
type Editor = NodeViewProps['editor']

export interface FigureOptions {
  /** URL of an asset's file. */
  assetUrl: (assetId: string) => string
  /**
   * The work's cover asset; the figure showing it is marked. A getter, because Tiptap copies
   * option objects (a ref passed here would lose its reactivity).
   */
  cover: () => string | null
  setCover: (assetId: string | null) => void
}

/**
 * An image asset with a caption: ``{type: 'figure', attrs: {assetId, caption}}``. It is one block
 * (an atom) that can be dragged by its handle or moved with buttons. The server stores only the
 * asset ID, so the URL is resolved here.
 */
export const Figure = Node.create<FigureOptions>({
  name: 'figure',
  group: 'block',
  atom: true,
  draggable: true,
  selectable: true,

  addOptions() {
    return { assetUrl: () => '', cover: () => null, setCover: () => undefined }
  },

  addAttributes() {
    return {
      assetId: {
        default: null,
        parseHTML: (element) => element.getAttribute('data-asset-id'),
        renderHTML: (attributes) => ({ 'data-asset-id': attributes.assetId }),
      },
      caption: {
        default: '',
        parseHTML: (element) => element.querySelector('figcaption')?.textContent ?? '',
        renderHTML: () => ({}),
      },
    }
  },

  // Only our own figures are parsed back (copy and paste between editors); other images are not
  // assets, so they are dropped rather than hot-linked.
  parseHTML() {
    return [{ tag: 'figure[data-asset-id]' }]
  },

  renderHTML({ node, HTMLAttributes }) {
    const caption = String(node.attrs.caption ?? '')
    return [
      'figure',
      mergeAttributes(HTMLAttributes),
      ['img', { src: this.options.assetUrl(String(node.attrs.assetId)), alt: caption }],
      ['figcaption', {}, caption],
    ]
  },

  renderText({ node }) {
    return node.attrs.caption ? `[图片：${node.attrs.caption}]` : '[图片]'
  },

  addNodeView() {
    return VueNodeViewRenderer(FigureView)
  },
})

/** Insert image figures at ``position`` (default: the selection). */
export function insertFigures(editor: Editor, assetIds: string[], position?: number): void {
  const nodes = assetIds.map((assetId) => ({ type: Figure.name, attrs: { assetId, caption: '' } }))
  const chain = editor.chain().focus()
  ;(position === undefined ? chain.insertContent(nodes) : chain.insertContentAt(position, nodes)).run()
}

/** Whether the figure at ``position`` has a block before (-1) or after (1) it to swap with. */
export function canMoveFigure(editor: Editor, position: number, direction: -1 | 1): boolean {
  const $pos = editor.state.doc.resolve(position)
  return !!$pos.parent.maybeChild($pos.index() + direction)
}

/** Swap the figure at ``position`` with the block before (-1) or after (1) it, as one undo step. */
export function moveFigure(editor: Editor, position: number, direction: -1 | 1): void {
  const { state } = editor
  const node = state.doc.nodeAt(position)
  if (!node || node.type.name !== Figure.name || !canMoveFigure(editor, position, direction)) return
  const $pos = state.doc.resolve(position)
  const sibling = $pos.parent.child($pos.index() + direction)
  const end = position + node.nodeSize
  const tr = state.tr
  let target: number
  if (direction < 0) {
    target = position - sibling.nodeSize
    tr.delete(position, end).insert(target, node)
  } else {
    target = position + sibling.nodeSize
    tr.insert(end + sibling.nodeSize, node).delete(position, end)
  }
  tr.setSelection(NodeSelection.create(tr.doc, target)).scrollIntoView()
  editor.view.dispatch(tr)
  editor.commands.focus()
}
