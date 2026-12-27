import type { ShellPart } from '@/app/shell'
import { inDesktopApp } from '@/shared/native/desktop'

import OpenPage from './OpenPage'
import TrayMenu from './TrayMenu'
import WindowLook from './WindowLook'

/** What only the desktop app has; in a browser nothing is asked for it. */
export const background: ShellPart[] = inDesktopApp()
  ? [
      { id: 'tray-menu', order: 20, component: TrayMenu },
      { id: 'open-page', order: 20, component: OpenPage },
      { id: 'window-look', order: 20, component: WindowLook },
    ]
  : []
