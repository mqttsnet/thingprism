import type { ShellPart } from '@/app/shell'

import BoardPart from './BoardPart'

export const background: ShellPart[] = [{ id: 'board', order: 40, component: BoardPart }]
