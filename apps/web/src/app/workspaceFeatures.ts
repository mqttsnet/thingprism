import type { Schemas } from '@/shared/api/client'

/**
 * What a workspace has been given. A platform admin turns features on or off per workspace; the
 * server refuses the routes of a feature that is off, and the app hides its pages and search. Every
 * folder of src/features belongs to at most one feature, listed here once; folders that are not
 * listed (team, notifications, settings, administration) are in every workspace.
 */
export type Feature = Schemas['Feature']

export interface FeatureInfo {
  key: Feature
  /** Message keys. */
  label: string
  description: string
  /** Features it cannot work without; the server refuses a plan that leaves one out. */
  requires: Feature[]
}

export const FEATURES: readonly FeatureInfo[] = [
  { key: 'accounts', label: 'features.accounts', description: 'features.accountsHint', requires: [] },
  { key: 'gateway', label: 'features.gateway', description: 'features.gatewayHint', requires: ['accounts'] },
]

const FOLDER_FEATURE: Record<string, Feature> = {
  overview: 'accounts',
  accounts: 'accounts',
  pools: 'accounts',
  proxies: 'accounts',
  instances: 'accounts',
  usage: 'accounts',
  toolkit: 'accounts',
  devices: 'accounts',
  board: 'accounts',
  gateway: 'gateway',
}

/** The feature of a module found by `import.meta.glob('../features/*\/…')`, from its folder. */
export function featureOfPath(path: string): Feature | undefined {
  const folder = /\/features\/([^/]+)\//.exec(path)?.[1]
  return folder ? FOLDER_FEATURE[folder] : undefined
}

/** Whether something of `feature` is available with `features` on (unknown features: all on). */
export function enabled(feature: Feature | undefined, features: readonly string[] | null | undefined): boolean {
  return !feature || !features || features.includes(feature)
}

/** Items from every module of a glob, each stamped with the feature of the folder it came from. */
export function fromModules<M, T extends object>(
  modules: Record<string, M>,
  pick: (module: M) => readonly T[] | undefined,
): (T & { feature?: Feature })[] {
  return Object.entries(modules).flatMap(([path, module]) => {
    const feature = featureOfPath(path)
    return (pick(module) ?? []).map((item) => (feature ? { ...item, feature } : item))
  })
}

/** Turns on what `features` needs, or (when turning one off) what needs it, so a plan stays whole. */
export function completeFeatures(features: Feature[], changed: Feature, on: boolean): Feature[] {
  const chosen = new Set(features)
  const add = (key: Feature) => {
    chosen.add(key)
    FEATURES.find((f) => f.key === key)?.requires.forEach(add)
  }
  const remove = (key: Feature) => {
    chosen.delete(key)
    FEATURES.filter((f) => f.requires.includes(key)).forEach((f) => remove(f.key))
  }
  if (on) add(changed)
  else remove(changed)
  return FEATURES.map((f) => f.key).filter((key) => chosen.has(key))
}
