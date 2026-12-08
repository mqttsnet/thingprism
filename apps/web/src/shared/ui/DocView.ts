import { defineComponent, h, type PropType, type VNode, type VNodeChild } from 'vue'

import type { DocNode } from '../lib/doc'

/**
 * Read-only rendering of a saved document (revision previews, conflict comparison). Builds VNodes
 * from the JSON, so no HTML string from the document is ever injected.
 */
export default defineComponent({
  name: 'DocView',
  props: {
    doc: { type: Object as PropType<DocNode>, required: true },
    title: { type: String, default: '' },
    /** URL of an image asset by ID. */
    assetUrl: { type: Function as PropType<(assetId: string) => string>, required: true },
  },
  setup(props) {
    function inline(node: DocNode): VNodeChild[] {
      return (node.content ?? []).map((child) => {
        if (child.type === 'hardBreak') return h('br')
        let out: VNodeChild = child.text ?? ''
        for (const mark of child.marks ?? []) {
          if (mark.type === 'bold') out = h('strong', out)
          else if (mark.type === 'italic') out = h('em', out)
          else if (mark.type === 'strike') out = h('s', out)
          else if (mark.type === 'underline') out = h('u', out)
          else if (mark.type === 'link') {
            out = h('a', { href: String(mark.attrs?.href ?? ''), target: '_blank', rel: 'noopener noreferrer' }, out)
          }
        }
        return out
      })
    }

    function block(node: DocNode): VNode | null {
      const children = () => (node.content ?? []).map(block)
      switch (node.type) {
        case 'paragraph':
          return h('p', inline(node))
        case 'heading':
          return h(node.attrs?.level === 3 ? 'h3' : 'h2', inline(node))
        case 'bulletList':
          return h('ul', children())
        case 'orderedList':
          return h('ol', { start: node.attrs?.start ?? 1 }, children())
        case 'listItem':
          return h('li', children())
        case 'blockquote':
          return h('blockquote', children())
        case 'horizontalRule':
          return h('hr')
        case 'figure': {
          const caption = String(node.attrs?.caption ?? '')
          return h('figure', [
            h('img', { src: props.assetUrl(String(node.attrs?.assetId ?? '')), alt: caption, loading: 'lazy' }),
            caption ? h('figcaption', caption) : null,
          ])
        }
        default:
          return null
      }
    }

    return () =>
      h('article', { class: 'tp-doc' }, [
        props.title ? h('h1', props.title) : null,
        ...(props.doc.content ?? []).map(block),
      ])
  },
})
