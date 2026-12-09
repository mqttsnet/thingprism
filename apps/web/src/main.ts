import '@fontsource-variable/dm-sans'
import './app/styles.css'

import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './app/App.vue'
import { router } from './app/router'

createApp(App).use(createPinia()).use(router).use(VueQueryPlugin).mount('#app')
