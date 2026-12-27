import type { ShellPart } from '@/app/shell'

import ExportSheet from './components/ExportSheet.vue'
import ImportSheet from './components/ImportSheet.vue'

export const background: ShellPart[] = [
  { id: 'transfer-export', component: ExportSheet },
  { id: 'transfer-import', component: ImportSheet },
]
