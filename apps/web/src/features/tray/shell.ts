import type { ShellPart } from '@/app/shell'
import { inDesktopApp } from '@/shared/native/desktop'

import TrayMenu from './TrayMenu'

/** Only the desktop app has a tray; in a browser nothing is asked for it. */
export const background: ShellPart[] = inDesktopApp() ? [{ id: 'tray-menu', order: 20, component: TrayMenu }] : []
