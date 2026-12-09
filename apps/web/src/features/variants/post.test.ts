import { describe, expect, it } from 'vitest'

import { charCount, cleanTags, composeBody, pictures, postText, ratioValue } from './post'

describe('platform version text', () => {
  it('round-trips text and pictures', () => {
    const body = composeBody('第一行\n\n• 要点', [{ assetId: 'a', caption: '' }])
    expect(body.content?.[0]).toEqual({ type: 'figure', attrs: { assetId: 'a', caption: '' } })
    expect(body.content?.[2]).toEqual({ type: 'paragraph' })
    expect(postText(body)).toBe('第一行\n\n• 要点')
    expect(pictures(body)).toEqual([{ assetId: 'a', caption: '' }])
  })

  it('reads rich documents the way the server does', () => {
    const body = {
      type: 'doc',
      content: [
        { type: 'heading', attrs: { level: 2 }, content: [{ type: 'text', text: '标题' }] },
        {
          type: 'orderedList',
          content: [{ type: 'listItem', content: [{ type: 'paragraph', content: [{ type: 'text', text: '一' }] }] }],
        },
      ],
    }
    expect(postText(body)).toBe('标题\n1. 一')
  })

  it('cleans topics and counts characters', () => {
    expect(cleanTags(['#陶艺', ' 手作 ', '陶艺', '##'])).toEqual(['陶艺', '手作'])
    expect(charCount('陶杯😀')).toBe(3)
    expect(ratioValue('3:4')).toBe(0.75)
  })
})
