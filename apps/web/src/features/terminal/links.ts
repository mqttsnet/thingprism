import type { IBufferRange, ILinkHandler, Terminal } from '@xterm/xterm'

import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { confirm } from '@/shared/ui/dialogs'

/** As the browser would open it: a name that only looks like another one is spelled out. */
function addressOf(text: string): URL | null {
  const url = URL.canParse(text) ? new URL(text) : null
  return url && /^https?:$/.test(url.protocol) ? url : null
}

/** What stands on the screen where a link is. */
function shownAt(terminal: Terminal, { start, end }: IBufferRange): string {
  let text = ''
  for (let y = start.y; y <= end.y; y++) {
    const line = terminal.buffer.active.getLine(y - 1)
    text += line?.translateToString(false, y === start.y ? start.x - 1 : 0, y === end.y ? end.x : undefined) ?? ''
  }
  return text.trim()
}

/**
 * For links whose text a program chose freely (OSC 8). Such a link can say one address and open another,
 * and what a program prints may come from a page it has read. The real address shows while the pointer is
 * on it, and is asked about when the text is not that address.
 */
export function hiddenLinks(terminal: () => Terminal | undefined, hovered: (address: string | null) => void): ILinkHandler {
  return {
    async activate(_event, target, range) {
      const address = addressOf(target)
      const from = terminal()
      if (!address || !from) return
      const honest = addressOf(shownAt(from, range))?.href === address.href
      if (honest || (await confirm({ title: t('terminal.openLink', { host: address.host }), description: address.href, action: t('terminal.open') }))) {
        openExternal(address.href)
      }
    },
    hover: (_event, target) => hovered(addressOf(target)?.href ?? null),
    leave: () => hovered(null),
  }
}
