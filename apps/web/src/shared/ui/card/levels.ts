/** Little and nothing left have the same two colours everywhere, whoever's the card is. */
export type Level = 'fine' | 'low' | 'out'

const LOW = 20

export const levelOf = (left: number | null | undefined, low: number = LOW): Level => (left == null ? 'fine' : left <= 0 ? 'out' : left < low ? 'low' : 'fine')
