import { describe, expect, it } from 'vitest'

import { docKey, docText, emptyDoc, figureAssetIds, type DocNode } from './doc'

const doc: DocNode = {
  type: 'doc',
  content: [
    { type: 'heading', attrs: { level: 2, textAlign: null }, content: [{ type: 'text', text: '春天' }] },
    {
      type: 'paragraph',
      content: [
        { type: 'text', text: '去' },
        { type: 'text', text: '公园', marks: [{ type: 'link', attrs: { href: 'https://example.com', target: '_blank' } }] },
      ],
    },
    { type: 'figure', attrs: { assetId: 'a1', caption: ' 樱花 ' } },
    { type: 'bulletList', content: [{ type: 'listItem', content: [{ type: 'figure', attrs: { assetId: 'a2', caption: '' } }] }] },
  ],
}

describe('doc helpers', () => {
  it('lists figures in document order', () => {
    expect(figureAssetIds(doc)).toEqual(['a1', 'a2'])
  })

  it('renders text with captions', () => {
    expect(docText(doc)).toBe('春天\n去公园\n[图片： 樱花 ]\n[图片]')
  })

  it('compares documents the way the server stores them', () => {
    const stored = structuredClone(doc)
    stored.content![0]!.attrs = { level: 2 }
    stored.content![1]!.content![1]!.marks = [{ type: 'link', attrs: { href: 'https://example.com' } }]
    stored.content![2]!.attrs = { assetId: 'a1', caption: '樱花' }
    expect(docKey(stored)).toBe(docKey(doc))

    const edited = structuredClone(stored)
    edited.content![2]!.attrs = { assetId: 'a1', caption: '桃花' }
    expect(docKey(edited)).not.toBe(docKey(doc))
    expect(docKey({ type: 'doc' })).toBe(docKey(emptyDoc()))
  })
})
