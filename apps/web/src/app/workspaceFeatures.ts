import type { Schemas } from '@/shared/api/client'

/**
 * What a workspace has been given (功能开通). A platform admin turns features on or off per
 * workspace; the server refuses the routes of a feature that is off, and the app hides its pages,
 * commands and home-page cards. Every folder of src/features belongs to at most one feature, listed
 * here once (the server's FEATURE_OF_DOMAIN says the same for its modules); folders that are not
 * listed (members, audit, notifications, personal settings, administration) are in every workspace.
 */

export type Feature = Schemas['Feature']

export interface FeatureInfo {
  key: Feature
  label: string
  description: string
  /** Features it cannot work without; the server refuses a plan that leaves one out. */
  requires: Feature[]
}

export const FEATURES: readonly FeatureInfo[] = [
  { key: 'content', label: '内容创作', description: '作品、平台稿、素材库和资料。', requires: [] },
  { key: 'ai', label: 'AI 助手与任务', description: '写作助手、AI 任务、定时任务和 MCP 接入。', requires: ['content'] },
  { key: 'accounts', label: '账号与环境', description: '平台账号、浏览器环境、代理线路和官方接口授权。', requires: [] },
  { key: 'publishing', label: '分发与复盘', description: '发布任务、排期、发布记录和数据复盘。', requires: ['content', 'accounts'] },
]

export const FEATURE_LABELS = Object.fromEntries(FEATURES.map((f) => [f.key, f.label])) as Record<Feature, string>

const FOLDER_FEATURE: Record<string, Feature> = {
  editor: 'content',
  library: 'content',
  media: 'content',
  research: 'content',
  variants: 'content',
  ai: 'ai',
  agent: 'ai',
  accounts: 'accounts',
  channels: 'accounts',
  publishing: 'publishing',
  insights: 'publishing',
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
  pick: (module: M) => T[] | undefined,
): (T & { feature?: Feature })[] {
  return Object.entries(modules).flatMap(([path, module]) => {
    const feature = featureOfPath(path)
    return (pick(module) ?? []).map((item) => (feature ? { ...item, feature } : item))
  })
}

/** Turns on what `features` needs, or (when turning one off) what needs it, so a plan stays whole. */
export function completeFeatures(features: Feature[], changed: Feature, on: boolean): Feature[] {
  const chosen = new Set(features)
  if (on) {
    const add = (key: Feature) => {
      chosen.add(key)
      FEATURES.find((f) => f.key === key)?.requires.forEach(add)
    }
    add(changed)
  } else {
    const remove = (key: Feature) => {
      chosen.delete(key)
      FEATURES.filter((f) => f.requires.includes(key)).forEach((f) => remove(f.key))
    }
    remove(changed)
  }
  return FEATURES.map((f) => f.key).filter((key) => chosen.has(key))
}
