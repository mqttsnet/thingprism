import './app/styles/index.css'

import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './app/App.vue'
import { i18n } from './app/i18n'
import { router } from './app/router'
import { recoverFromStaleChunks } from './app/updates/staleChunks'
import { mountSprite } from './shared/icons/sprite'

recoverFromStaleChunks(router)
mountSprite()
createApp(App).use(createPinia()).use(router).use(VueQueryPlugin).use(i18n).mount('#app')
