import '@fontsource-variable/dm-sans'
import './app/styles.css'

import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './app/App.vue'
import { i18n } from './app/i18n'
import { router } from './app/router'
import { recoverFromStaleChunks } from './app/updates/staleChunks'

recoverFromStaleChunks(router)
createApp(App).use(createPinia()).use(router).use(VueQueryPlugin).use(i18n).mount('#app')
