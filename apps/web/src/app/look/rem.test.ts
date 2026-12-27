import { describe, expect, it } from 'vitest'

import { pxToRem } from '../../../rem.ts'

describe('lengths in rem', () => {
  it('turns written pixels into rem, so one number scales the interface', () => {
    expect(pxToRem('16px')).toBe('1rem')
    expect(pxToRem('10px 14px')).toBe('0.625rem 0.875rem')
    expect(pxToRem('calc(100% - 22px)')).toBe('calc(100% - 1.375rem)')
    expect(pxToRem('-4px')).toBe('-0.25rem')
  })

  it('keeps hairlines, and everything that is no length', () => {
    expect(pxToRem('1px solid var(--tp-border)')).toBe('1px solid var(--tp-border)')
    expect(pxToRem('0.5px')).toBe('0.5px')
    expect(pxToRem('var(--step-10px)')).toBe('var(--step-10px)')
  })
})
