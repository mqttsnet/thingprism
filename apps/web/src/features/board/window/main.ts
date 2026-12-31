import '@/app/styles/tokens.css'
import '@/app/styles/base.css'
import '@/app/styles/motion.css'
import './window.css'

import { createApp, type App } from 'vue'

import { LOCALES } from '@/shared/i18n'
import { i18n } from '@/shared/i18n/text'
import { mountSprite } from '@/shared/icons/sprite'
import shared from '@/shared/messages'
import { currentShell } from '@/shared/native/platform'

import board from '../messages'
import { desktopShell } from './shell'
import WindowPage from './WindowPage.vue'

/**
 * The page of the two small windows on the desktop: `board.html?part=board` and `?part=glance`. It asks the server
 * for nothing and knows nobody; all it shows comes from the page in the main window, through the desktop app. In a
 * browser `?pretend` puts a desktop with invented accounts around it.
 */
const query = new URLSearchParams(location.search)
const part = query.get('part') === 'glance' ? 'glance' : 'board'

for (const locale of LOCALES) i18n.global.setLocaleMessage(locale, { ...shared[locale], ...board[locale] })
mountSprite()

async function page(): Promise<App | undefined> {
  if (currentShell() === 'desktop') return createApp(WindowPage, { part, shell: desktopShell })
  if (!query.has('pretend')) return undefined
  const { pretendDesktop } = await import('./pretend')
  return pretendDesktop(query)
}
void page().then((app) => app?.mount('#board'))
