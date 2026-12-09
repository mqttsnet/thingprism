import { describe, expect, it } from 'vitest'

import { renderLight } from './markdown'

describe('renderLight', () => {
  it('renders paragraphs, headings, lists and marks', () => {
    expect(renderLight('## 小结\n\n- **釉色** 偏青\n- 温度 *1280℃*\n\n结论见 [1]。')).toBe(
      '<h4>小结</h4><ul><li><strong>釉色</strong> 偏青</li><li>温度 <em>1280℃</em></li></ul>' +
        '<p>结论见 <sup class="cite">[1]</sup>。</p>',
    )
    expect(renderLight('1. 一\n2. 二\n> 引用')).toBe('<ol><li>一</li><li>二</li></ol><blockquote><p>引用</p></blockquote>')
  })

  it('escapes HTML and only links http(s)', () => {
    expect(renderLight('<img src=x onerror=alert(1)> [a](javascript:alert(1)) [b](https://x.example/)')).toBe(
      '<p>&lt;img src=x onerror=alert(1)&gt; [a](javascript:alert(1)) ' +
        '<a href="https://x.example/" target="_blank" rel="noopener noreferrer">b</a></p>',
    )
  })
})
