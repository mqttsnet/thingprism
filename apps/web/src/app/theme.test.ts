import { describe, expect, it } from 'vitest'

import { ACCOUNT_COLORS } from './accountColors'
import { ACCENTS, contrast, paletteOf, seenOn, TONES, type Accent, type Tone } from './theme'

const accents = Object.keys(ACCENTS) as Accent[]
const tones = Object.keys(TONES) as Tone[]
const WORDS = 4.5
const SIGNS = 3

describe.each([
  ['light', false],
  ['dark', true],
] as const)('what is seen in the %s theme', (theme, dark) => {
  const plain = paletteOf({ dark, accent: 'coral', tone: 'prism', moreContrast: false })
  const grounds = [plain.surface, plain.soft, plain.softStrong]

  it.each(['text', 'textMuted', 'warning', 'error', 'info'] as const)('reads %s on every ground', (name) => {
    for (const ground of grounds) expect(contrast(plain[name], ground)).toBeGreaterThanOrEqual(WORDS)
  })

  it('sees the signs that are no words', () => {
    for (const name of ['textFaint', 'success'] as const) for (const ground of grounds) expect(contrast(plain[name], ground)).toBeGreaterThanOrEqual(SIGNS)
  })

  it.each(tones)('reads the rail and the bars on the wallpaper %s', (tone) => {
    const { base, lights } = TONES[tone][theme]
    for (const ground of [base, ...(lights ?? [])]) for (const name of ['text', 'textMuted'] as const) expect(contrast(plain[name], ground)).toBeGreaterThanOrEqual(WORDS)
  })

  it.each(accents)('reads the main button and sees the focus with the accent %s', (accent) => {
    const p = paletteOf({ dark, accent, tone: 'prism', moreContrast: false })
    for (const ground of [p.primary, p.primaryHover, p.primaryPressed]) expect(contrast(p.onPrimary, ground)).toBeGreaterThanOrEqual(WORDS)
    for (const ground of grounds) expect(contrast(p.focus, ground)).toBeGreaterThanOrEqual(SIGNS)
  })

  it('has colours of accounts that differ from the ground, though a name always stands beside them', () => {
    for (const color of ACCOUNT_COLORS[theme]) expect(contrast(color, plain.surface)).toBeGreaterThanOrEqual(2)
  })
})

it('changes a colour only as far as it takes', () => {
  expect(seenOn('#000000', ['#FFFFFF'], false)).toBe('#000000')
  expect(contrast(seenOn('#03C9D7', ['#FFFFFF'], false), '#FFFFFF')).toBeLessThan(3.2)
  expect(contrast('#FFFFFF', '#000000')).toBe(21)
})
