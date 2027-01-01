import './app/styles/index.css'

import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './app/App.vue'
import './app/cards'
import { i18n } from './app/i18n'
import { router } from './app/router'
import { recoverFromStaleChunks } from './app/updates/staleChunks'
import { mountSprite } from './shared/icons/sprite'

recoverFromStaleChunks(router)
mountSprite()
// Answers of the server are replaced, never changed in place, so nothing inside them has to be watched:
// that costs a proxy for every field of every row.
const queryClientConfig = { defaultOptions: { queries: { shallow: true } } }
createApp(App).use(createPinia()).use(router).use(VueQueryPlugin, { queryClientConfig }).use(i18n).mount('#app')
