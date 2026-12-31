import { createApp } from 'vue'

import PretendDesktop from './PretendDesktop.vue'

export const pretendDesktop = (query: URLSearchParams) => createApp(PretendDesktop, { query })
