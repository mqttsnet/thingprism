import type { GatewayModel } from './api'

/** A model somebody may choose. `maker`: the vendor whose model it is, whoever answers. */
export type ModelChoice = Pick<GatewayModel, 'name'> & Partial<Pick<GatewayModel, 'alias_of' | 'maker' | 'makes'>>

/** Of a company nobody here knows, or nobody can tell. */
export const OTHER = 'other'
export const makerOf = (model: ModelChoice): string => model.maker ?? OTHER

/** For a conversation, which is what every tool here has: those the gateway gives to one of these accounts. */
export function answeredBy(models: readonly GatewayModel[], accounts: readonly string[]): ModelChoice[] {
  const members = new Set(accounts)
  return models.filter((m) => m.enabled && !m.makes && !m.name.endsWith('*') && m.order.some((step) => members.has(step.account_id)))
}

/** The same for a tool that asks the account's service itself: by the names that service has, and none from here. */
export function listedBy(models: readonly GatewayModel[], account: string): ModelChoice[] {
  return models
    .filter((m) => !m.alias_of && !m.makes)
    .flatMap((m) => m.order.filter((step) => step.account_id === account).map((step) => ({ name: step.model ?? m.name, maker: m.maker })))
}

const natural = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })
/** The latest first: 6.3 before 6.2 before 4o. What holds no conversation (pictures, embeddings) comes after. */
const latestFirst = (a: ModelChoice, b: ModelChoice) => Number(!!a.makes) - Number(!!b.makes) || natural.compare(b.name, a.name)

/** Who made them: `first` if somebody is meant to come first, then whoever has the most, and the unknown ones at the end. */
export function makersOf(models: readonly ModelChoice[], first?: string | null): { id: string; count: number }[] {
  const counts = new Map<string, number>()
  for (const model of models) counts.set(makerOf(model), (counts.get(makerOf(model)) ?? 0) + 1)
  return [...counts]
    .map(([id, count]) => ({ id, count }))
    .sort((a, b) => Number(b.id === first) - Number(a.id === first) || Number(a.id === OTHER) - Number(b.id === OTHER) || b.count - a.count || natural.compare(a.id, b.id))
}

/** `opus45`, `opus 4.5` and `opus-4-5` are the same to whoever looks for it. */
const plain = (text: string) => text.toLowerCase().replace(/[\s._/:-]+/g, '')

/**
 * What somebody means by `query`, the nearest first. Every word has to be in the name, in the model behind an
 * alias or in the maker's name; how the parts of a name are joined makes no difference.
 */
export function searchModels<M extends ModelChoice>(models: readonly M[], query: string, makerName: (id: string) => string = (id) => id): M[] {
  const words = query.trim().split(/\s+/).map(plain).filter(Boolean)
  if (!words.length) return [...models]
  const whole = words.join('')
  const near = (model: M) => {
    const name = plain(model.name)
    return name === whole ? 0 : name.startsWith(whole) ? 1 : name.includes(whole) ? 2 : 3
  }
  return models
    .filter((model) => {
      const text = [model.name, model.alias_of ?? '', makerName(makerOf(model))].map(plain).join(' ')
      return words.every((word) => text.includes(word))
    })
    .map((model) => ({ model, near: near(model) }))
    .sort((a, b) => a.near - b.near || latestFirst(a.model, b.model))
    .map(({ model }) => model)
}

/** Maker by maker, the latest first. Aliases were named by somebody here, so they come before everything. */
export function groupModels<M extends ModelChoice>(models: readonly M[], first?: string | null): { id: string; models: M[] }[] {
  const named = models.filter((model) => model.alias_of)
  const rest = models.filter((model) => !model.alias_of)
  return [
    ...(named.length ? [{ id: 'alias', models: named }] : []),
    ...makersOf(rest, first).map(({ id }) => ({ id, models: rest.filter((model) => makerOf(model) === id).sort(latestFirst) })),
  ]
}

const KEPT = 5
/** The last ones somebody has chosen in this browser, in one preference. */
export const recentModels = (kept: string): string[] => kept.split('\n').filter(Boolean)
export const withRecent = (kept: string, name: string): string => [name, ...recentModels(kept).filter((one) => one !== name)].slice(0, KEPT).join('\n')
