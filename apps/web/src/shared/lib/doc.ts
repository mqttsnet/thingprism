/**
 * The rich-text document format shared with the server (Tiptap JSON, schemaVersion 1). The server
 * validates and normalizes it; see server/src/thingprism/modules/content/document.py.
 */

export interface DocMark {
  type: string
  attrs?: Record<string, unknown>
}

export interface DocNode {
  type: string
  attrs?: Record<string, unknown>
  content?: DocNode[]
  text?: string
  marks?: DocMark[]
}

export function emptyDoc(): DocNode {
  return { type: 'doc', content: [{ type: 'paragraph' }] }
}

/** Asset IDs of the figures, in document order. */
export function figureAssetIds(node: DocNode): string[] {
  if (node.type === 'figure') return [String(node.attrs?.assetId ?? '')]
  return (node.content ?? []).flatMap(figureAssetIds)
}

/** Text of a document, one line per block; figures show their caption. */
export function docText(node: DocNode): string {
  const lines: string[] = []
  const inline = (n: DocNode) => (n.content ?? []).map((c) => c.text ?? '\n').join('')
  const visit = (n: DocNode) => {
    if (n.type === 'paragraph' || n.type === 'heading') lines.push(inline(n))
    else if (n.type === 'figure') lines.push(`[图片${n.attrs?.caption ? `：${n.attrs.caption}` : ''}]`)
    else (n.content ?? []).forEach(visit)
  }
  visit(node)
  return lines.filter((line) => line.trim()).join('\n')
}

/**
 * A canonical form of a document for comparing two versions, following the server's
 * normalization: only the attributes and marks it keeps, captions trimmed. Two documents with the
 * same key are stored the same.
 */
export function docKey(node: DocNode): string {
  return JSON.stringify(canonical(node))
}

function canonical(node: DocNode): unknown {
  if (node.type === 'text') {
    const marks = (node.marks ?? []).map((m) => (m.type === 'link' ? `link:${String(m.attrs?.href ?? '')}` : m.type))
    return marks.length ? [node.text ?? '', marks] : node.text ?? ''
  }
  const attrs: Record<string, unknown> = {}
  if (node.type === 'heading') attrs.level = node.attrs?.level ?? 2
  if (node.type === 'orderedList' && (node.attrs?.start ?? 1) !== 1) attrs.start = node.attrs?.start
  if (node.type === 'figure') {
    attrs.assetId = node.attrs?.assetId
    attrs.caption = String(node.attrs?.caption ?? '').trim()
  }
  const content = (node.content ?? []).map(canonical)
  if (node.type === 'doc' && !content.length) content.push(['paragraph', {}, []])
  return [node.type, attrs, content]
}
