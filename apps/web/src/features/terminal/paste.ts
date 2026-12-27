import { t } from '@/shared/i18n/text'
import { confirm } from '@/shared/ui/dialogs'
import { toastError } from '@/shared/ui/toast'

import { LONGEST } from './typing'

/** Lines that would be sent: a break at the very end adds none. */
export const linesIn = (text: string) => text.replace(/\r\n?/g, '\n').replace(/\n+$/, '').split('\n').length

/**
 * Whether pasted text may go in. Several lines are asked about first: a program that cannot tell pasted
 * text from typed text would run each of them. The question names their number, not the text: what goes
 * to a terminal is kept nowhere in the page.
 */
export async function mayPaste(text: string): Promise<boolean> {
  if (!text) return false
  if (text.length > LONGEST) {
    toastError(t('terminal.pasteTooLong', { most: LONGEST.toLocaleString() }))
    return false
  }
  const count = linesIn(text)
  if (count < 2 && !/[\r\n]$/.test(text)) return true
  return confirm({ title: t('terminal.pasteLines', { count }), description: t('terminal.pasteHint'), action: t('terminal.paste') })
}
