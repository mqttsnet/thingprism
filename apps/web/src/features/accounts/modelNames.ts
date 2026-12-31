import { t } from '@/shared/i18n/text'
import { askText } from '@/shared/ui/dialogs'

/** One a line, or with commas of any kind, without blanks and repeats. */
export const splitNames = (text: string): string[] => [...new Set(text.split(/[\n,，、]/).map((name) => name.trim()).filter(Boolean))]

/** The names of models, typed by hand for a service that gives no list. Null when it was closed. */
export async function askModelNames(account: string, before: readonly string[] = [], action?: string): Promise<string[] | null> {
  const text = await askText({
    title: t('accounts.models.title'),
    description: [account, t('accounts.models.hint')].filter(Boolean).join(' · '),
    value: before.join('\n'),
    placeholder: t('accounts.models.example'),
    long: true,
    ...(action ? { action } : {}),
  })
  return text === null ? null : splitNames(text)
}
