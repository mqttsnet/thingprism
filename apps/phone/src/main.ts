import '@ionic/vue/css/core.css'
import '@ionic/vue/css/normalize.css'
import '@ionic/vue/css/structure.css'
import '@ionic/vue/css/typography.css'
import '@ionic/vue/css/padding.css'
import '@ionic/vue/css/text-alignment.css'
import '@ionic/vue/css/flex-utils.css'
import '@ionic/vue/css/display.css'
import '@ionic/vue/css/palettes/dark.class.css'
import './theme.css'

import { IonicVue } from '@ionic/vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { setDesktopSite } from '@/app/phoneApp'

import App from './App.vue'
import { i18n } from './i18n'
import { router } from './router'

// Opening the phone app ends a choice of the computer pages made on this phone.
setDesktopSite(false)

const app = createApp(App)
  .use(IonicVue, { mode: 'ios', swipeBackEnabled: true })
  .use(createPinia())
  .use(router)
  .use(VueQueryPlugin, { queryClientConfig: { defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true } } } })
  .use(i18n)

void router.isReady().then(() => app.mount('#app'))
