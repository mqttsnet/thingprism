import type { ShellPart } from '@/app/shell'

import LiveConnection from './LiveConnection'

export const background: ShellPart[] = [{ id: 'live-connection', order: 0, component: LiveConnection }]
