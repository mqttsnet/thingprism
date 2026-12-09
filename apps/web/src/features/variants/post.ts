import type { DocNode } from '@/shared/lib/doc'

/**
 * A platform version is stored as a document in a fixed shape: its pictures first, in order, then
 * one plain paragraph per line of text (server: modules/content/variants.py). The form edits the
 * text and the picture list; these helpers convert between the two.
 */

export interface Picture {
  assetId: string
  caption: string
}

function inlineText(node: DocNode): string {
  return (node.content ?? []).map((c) => c.text ?? (c.type === 'hardBreak' ? '\n' : '')).join('')
}

function lines(nodes: DocNode[], prefix = ''): string[] {
  const out: string[] = []
  for (const node of nodes) {
    if (node.type === 'paragraph' || node.type === 'heading') {
      out.push(...inlineText(node).split('\n').map((line) => prefix + line))
    } else if (node.type === 'bulletList' || node.type === 'orderedList') {
      const start = Number(node.attrs?.start ?? 1)
      ;(node.content ?? []).forEach((item, index) => {
        const marker = node.type === 'bulletList' ? '• ' : `${start + index}. `
        lines(item.content ?? []).forEach((line, n) => out.push(prefix + (n === 0 ? marker : ' '.repeat(marker.length)) + line))
      })
    } else if (node.type === 'blockquote') {
      out.push(...lines(node.content ?? [], prefix))
    }
  }
  return out
}

/** The text of a platform version, line by line, without its pictures. */
export function postText(body: DocNode): string {
  return lines(body.content ?? []).join('\n').replace(/^\n+|\n+$/g, '')
}

export function pictures(body: DocNode): Picture[] {
  const found: Picture[] = []
  const visit = (node: DocNode) => {
    if (node.type === 'figure') found.push({ assetId: String(node.attrs?.assetId ?? ''), caption: String(node.attrs?.caption ?? '') })
    ;(node.content ?? []).forEach(visit)
  }
  visit(body)
  return found
}

export function composeBody(text: string, images: Picture[]): DocNode {
  const paragraphs: DocNode[] = text
    .split('\n')
    .map((line) => (line ? { type: 'paragraph', content: [{ type: 'text', text: line }] } : { type: 'paragraph' }))
  return {
    type: 'doc',
    content: [...images.map((p) => ({ type: 'figure', attrs: { assetId: p.assetId, caption: p.caption } })), ...paragraphs],
  }
}

/** Topics as the server keeps them: without #, trimmed, no duplicates. */
export function cleanTags(raw: string[]): string[] {
  const out: string[] = []
  for (const item of raw) {
    const tag = item.replace(/\s+/g, ' ').replace(/^[#＃\s]+|[#＃\s]+$/g, '')
    if (tag && !out.includes(tag)) out.push(tag)
  }
  return out
}

/** Characters as the platforms count them (one per code point). */
export function charCount(text: string): number {
  return [...text].length
}

/** "3:4" → 0.75 */
export function ratioValue(ratio: string): number {
  const [w, h] = ratio.split(':').map(Number)
  return w && h ? w / h : 1
}
