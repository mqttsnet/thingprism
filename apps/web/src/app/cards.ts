import { extendCards, type CardChange, type CardExtension, type CardExtensions } from '@/shared/ui/card'

import { useWorkspace } from './useWorkspace'
import { enabled, featureOfPath } from './workspaceFeatures'

/** What features add to the cards of others, from `src/features/<name>/cards.ts` (default export: `CardExtensions`). */
const modules = import.meta.glob<{ default: CardExtensions }>('../features/*/cards.ts', { eager: true })

for (const [path, module] of Object.entries(modules)) {
  const feature = featureOfPath(path)
  const ofTheWorkspace = (extension: CardExtension<never>): CardExtension<never> => () => {
    const { workspace } = useWorkspace()
    const unchanged: CardChange<never> = (card) => card
    return enabled(feature, workspace.value?.features) ? extension() : unchanged
  }
  const own = Object.entries(module.default) as [string, CardExtension<never>][]
  extendCards(Object.fromEntries(own.map(([kind, extension]) => [kind, ofTheWorkspace(extension)])))
}
