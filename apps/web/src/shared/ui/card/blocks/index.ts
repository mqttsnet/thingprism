import type { Component } from 'vue'

import type { CardBlock } from '../types'
import CardFacts from './CardFacts.vue'
import CardFigure from './CardFigure.vue'
import CardLogos from './CardLogos.vue'
import CardMeters from './CardMeters.vue'
import CardNote from './CardNote.vue'
import CardShares from './CardShares.vue'
import CardWords from './CardWords.vue'

/** Every kind of block and what draws it. A new one is a type in ../types.ts, a component here, and its look in ../card.css. */
export const BLOCKS: Record<Exclude<CardBlock['type'], 'custom' | 'slot'>, Component> = {
  meters: CardMeters,
  figure: CardFigure,
  facts: CardFacts,
  logos: CardLogos,
  shares: CardShares,
  note: CardNote,
  words: CardWords,
}
