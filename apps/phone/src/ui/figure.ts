import { mergeAttributes, Node } from '@tiptap/vue-3'

/**
 * The document's image block (`{type: 'figure', attrs: {assetId, caption}}`, see the server's
 * modules/content/document.py) for the phone editor: shown as the image with its caption, moved or
 * removed as one block. The web editor's figure (apps/web/src/features/editor/extensions/figure.ts)
 * adds drag handles and caption editing for the computer.
 */
export const PhoneFigure = Node.create<{ assetUrl: (assetId: string) => string }>({
  name: 'figure',
  group: 'block',
  atom: true,
  selectable: true,

  addOptions() {
    return { assetUrl: () => '' }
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

  parseHTML() {
    return [{ tag: 'figure[data-asset-id]' }]
  },

  renderHTML({ node, HTMLAttributes }) {
    const caption = String(node.attrs.caption ?? '')
    const image = ['img', { src: this.options.assetUrl(String(node.attrs.assetId)), alt: caption }]
    return caption
      ? ['figure', mergeAttributes(HTMLAttributes), image, ['figcaption', {}, caption]]
      : ['figure', mergeAttributes(HTMLAttributes), image]
  },

  renderText({ node }) {
    return node.attrs.caption ? `[图片：${node.attrs.caption}]` : '[图片]'
  },
})
