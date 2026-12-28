import type { ShellPart } from '@/app/shell'

import AwakeHere from './components/AwakeHere.vue'
import ConnectSheet from './components/ConnectSheet.vue'

export const background: ShellPart[] = [{ id: 'connect-computer', component: ConnectSheet }]
export const general: ShellPart[] = [{ id: 'awake', order: 4, component: AwakeHere }]
