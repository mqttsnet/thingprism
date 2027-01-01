import type { ShellPart } from '@/app/shell'

import { inDesktopApp } from '@/shared/native/desktop'

import KeyTestSheet from './components/KeyTestSheet.vue'
import RefreshSetting from './components/RefreshSetting.vue'
import SignInSheet from './components/signIn/SignInSheet.vue'
import KeyFromLink from './KeyFromLink'

export const background: ShellPart[] = [
  { id: 'sign-in', component: SignInSheet },
  { id: 'key-test', component: KeyTestSheet },
  ...(inDesktopApp() ? [{ id: 'key-from-link', component: KeyFromLink }] : []),
]
export const general: ShellPart[] = [{ id: 'quota-refresh', order: 10, component: RefreshSetting }]
