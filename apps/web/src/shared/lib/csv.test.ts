import { describe, expect, it } from 'vitest'

import { BOM, csvCell, parseTable, toCsv, unguard } from './csv'

describe('csv', () => {
  it('reads cells copied from a spreadsheet, with quoted line breaks', () => {
    expect(parseTable('抖音\t美食号\t"第一行\n第二行"\n\n快手\t家居号\n')).toEqual([
      ['抖音', '美食号', '第一行\n第二行'],
      ['快手', '家居号'],
    ])
  })

  it('reads a CSV file with quotes, commas in cells and a byte-order mark', () => {
    expect(parseTable(BOM + '平台,名称,备注\r\n抖音,"美食号, 主号","说 ""你好"""\r\n')).toEqual([
      ['平台', '名称', '备注'],
      ['抖音', '美食号, 主号', '说 "你好"'],
    ])
  })

  it('falls back to full-width commas, then to spaces', () => {
    expect(parseTable('抖音，美食号')).toEqual([['抖音', '美食号']])
    expect(parseTable('抖音  美食号\n快手 家居号')).toEqual([
      ['抖音', '美食号'],
      ['快手', '家居号'],
    ])
  })

  it('writes cells a spreadsheet keeps as text, and reads them back', () => {
    expect(csvCell('=HYPERLINK("x")')).toBe(`"'=HYPERLINK(""x"")"`)
    expect(csvCell('-1')).toBe("'-1")
    expect(csvCell('普通')).toBe('普通')
    const csv = toCsv([['名称', '备注'], ['号', '@所有人, 注意']])
    expect(csv.startsWith(BOM)).toBe(true)
    expect(parseTable(csv).map((row) => row.map(unguard))).toEqual([
      ['名称', '备注'],
      ['号', '@所有人, 注意'],
    ])
  })
})
