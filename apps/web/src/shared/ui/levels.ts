/**
 * Little left and nothing left, everywhere the same: when it begins, and in which colour. A bar, a ring and the
 * dot beside it agree, whoever's they are.
 */
export type Level = 'fine' | 'low' | 'out'

const LOW = 20

export const levelOf = (left: number | null | undefined, low: number = LOW): Level => (left == null ? 'fine' : left <= 0 ? 'out' : left < low ? 'low' : 'fine')

/** `fine`: the colour while there is enough. */
export const levelColor = (left: number | null | undefined, { low, fine = 'var(--tp-success-fill)' }: { low?: number; fine?: string } = {}): string =>
  ({ fine, low: 'var(--tp-warning-fill)', out: 'var(--tp-error-fill)' })[levelOf(left, low)]
