import type { ShellPart } from '@/app/shell'

import MoveConversationSheet from './components/MoveConversationSheet.vue'
import TerminalSheet from './components/TerminalSheet.vue'

export const background: ShellPart[] = [
  { id: 'terminal', component: TerminalSheet },
  { id: 'move-conversation', component: MoveConversationSheet },
]
