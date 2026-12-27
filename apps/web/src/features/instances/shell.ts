import type { ShellPart } from '@/app/shell'

import QuotaBar from './components/QuotaBar.vue'
import SwitchSheet from './components/SwitchSheet.vue'
import TerminalSetting from './components/TerminalSetting.vue'
import WindowSheet from './components/WindowSheet.vue'

/** Windows are made and changed from several pages, so their sheets live in the frame. */
export const background: ShellPart[] = [
  { id: 'window-form', component: WindowSheet },
  { id: 'window-switch', component: SwitchSheet },
]
export const general: ShellPart[] = [{ id: 'terminal', order: 5, component: TerminalSetting }]
export const footer: ShellPart[] = [{ id: 'quota-bar', component: QuotaBar }]
