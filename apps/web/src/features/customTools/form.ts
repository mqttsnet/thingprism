import type { CustomTool, CustomToolFields } from './api'

/** What somebody types; the server and the computer look closer. */
export interface CustomToolForm {
  name: string
  command: string
  variable: string
}

export const formFor = (tool?: CustomTool): CustomToolForm => ({
  name: tool?.name ?? '',
  command: tool?.command ?? '',
  variable: tool?.home_variable ?? '',
})

export type Missing = 'name' | 'command' | 'variable'

/** The first field that cannot be right. */
export function wrongIn(form: CustomToolForm): Missing | null {
  if (!form.name.trim()) return 'name'
  if (!form.command.trim()) return 'command'
  return /^([A-Za-z_][A-Za-z0-9_]*)?$/.test(form.variable.trim()) ? null : 'variable'
}

/** The program at the front of the command, for telling what was looked for. */
export const programOf = (command: string) => /^\s*(?:"([^"]+)"|'([^']+)'|(\S+))/.exec(command)?.slice(1).find(Boolean) ?? ''

export const fieldsOf = (form: CustomToolForm): CustomToolFields => ({
  name: form.name.trim(),
  command: form.command.trim(),
  home_variable: form.variable.trim() || null,
})
