import type { ShellPart } from '@/app/shell'

import ExportSheet from './components/ExportSheet.vue'
import ImportSheet from './components/ImportSheet.vue'
import MoveSheet from './components/MoveSheet.vue'

export const background: ShellPart[] = [
  { id: 'transfer-export', component: ExportSheet },
  { id: 'transfer-import', component: ImportSheet },
  { id: 'transfer-move', component: MoveSheet },
]
