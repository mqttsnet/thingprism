/**
 * The card of this app, and everything a page needs for it. Import from here, never from the files beside it.
 *
 * A page describes its card (`CardModel`) and gives the description to `CardGrid`. What only it has goes into a
 * block of its own (`custom`) or a slot; what one feature adds to the cards of another, into `cards.ts`
 * (./extend.ts). How cards look is decided in ./card.css and nowhere else.
 */
export { default as CardBlocks } from './CardBlocks.vue'
export { default as CardGrid } from './CardGrid.vue'
export { default as EntityCard } from './EntityCard.vue'
export { addTo, defineCardExtensions, extendCards, type CardChange, type CardExtension, type CardExtensions } from './extend'
export * from './types'
