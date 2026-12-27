import type { ShellPart } from '@/app/shell'

import RefreshSetting from './components/RefreshSetting.vue'
import SignInSheet from './components/signIn/SignInSheet.vue'

export const background: ShellPart[] = [{ id: 'sign-in', component: SignInSheet }]
export const general: ShellPart[] = [{ id: 'quota-refresh', order: 10, component: RefreshSetting }]
