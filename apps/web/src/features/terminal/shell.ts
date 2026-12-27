import type { ShellPart } from '@/app/shell'

import TerminalSheet from './components/TerminalSheet.vue'

export const background: ShellPart[] = [{ id: 'terminal', component: TerminalSheet }]
