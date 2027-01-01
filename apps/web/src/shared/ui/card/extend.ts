import type { CardAction, CardBadge, CardBlock, CardFact, CardKinds, CardModel } from './types'

/**
 * How one feature adds to the cards of another without touching either of them: a fact, a badge, a button, a
 * block. It writes `src/features/<name>/cards.ts`, which is found by itself (app/cards.ts):
 *
 *     export default defineCardExtensions({
 *       account: () => {
 *         const today = useTokensToday() // other composables can be used here
 *         return (card, account) => addTo(card, { facts: [{ icon: 'chart', text: … }] })
 *       },
 *     })
 */
export type CardChange<T> = (card: CardModel, item: T) => CardModel
/** Runs once for every list of cards, in its setup. */
export type CardExtension<T> = () => CardChange<T>
export type CardExtensions = { [K in keyof CardKinds]?: CardExtension<CardKinds[K]> }

export const defineCardExtensions = (extensions: CardExtensions): CardExtensions => extensions

const known = new Map<string, Set<CardExtension<never>>>()

/** Answers how to take them away again. */
export function extendCards(extensions: CardExtensions): () => void {
  const added = Object.entries(extensions) as [string, CardExtension<never>][]
  for (const [kind, extension] of added) known.set(kind, (known.get(kind) ?? new Set()).add(extension))
  return () => added.forEach(([kind, extension]) => known.get(kind)?.delete(extension))
}

/** A card belongs to its own feature: what somebody else wants to add and cannot is left out, and the card stays. */
function carefully<R>(work: () => R, otherwise: R): R {
  try {
    return work()
  } catch (error) {
    console.error('something that adds to a card has failed', error)
    return otherwise
  }
}

/** Everything that is added to the cards of a kind, one after the other. To be called in a setup. */
export function useCardExtensions<T>(kind: string | undefined): CardChange<T> {
  const makers = [...((kind && known.get(kind)) || [])] as unknown as CardExtension<T>[]
  const changes = makers.map((make) => carefully(make, (card: CardModel) => card))
  return (card, item) => changes.reduce((now, change) => carefully(() => change(now, item), now), card)
}

type Maybe<T> = T | false | null | undefined

/** The card with more on it. Facts join the row of facts that is there. */
export function addTo(card: CardModel, more: { badges?: Maybe<CardBadge>[]; blocks?: Maybe<CardBlock>[]; facts?: Maybe<CardFact>[]; actions?: Maybe<CardAction>[] }): CardModel {
  const some = <V>(list: Maybe<V>[] | undefined) => (list ?? []).filter((one): one is V => !!one)
  const [badges, added, facts, actions] = [some(more.badges), some(more.blocks), some(more.facts), some(more.actions)]
  const blocks = [...some(card.blocks), ...added]
  if (facts.length) {
    const at = blocks.map((block) => block.type).lastIndexOf('facts')
    const row = blocks[at]
    if (row?.type === 'facts') blocks[at] = { ...row, items: [...row.items, ...facts] }
    else blocks.push({ type: 'facts', items: facts })
  }
  return { ...card, badges: [...(card.badges ?? []), ...badges], blocks, actions: [...some(card.actions), ...actions] }
}
