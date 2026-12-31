import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

import { remPlugin } from './rem.ts'

const apiTarget = process.env.THINGPRISM_API_URL ?? 'http://127.0.0.1:8736'
// The version this bundle is built as (package.json follows /VERSION). Pages compare it with the
// X-ThingPrism-Version header of API responses to notice that the server was updated.
const version: string = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')).version

export default defineConfig({
  plugins: [vue()],
  define: {
    __THINGPRISM_VERSION__: JSON.stringify(version),
    // vue-i18n feature flags: Composition API only, messages compiled without eval, no devtools.
    __VUE_I18N_FULL_INSTALL__: true,
    __VUE_I18N_LEGACY_API__: false,
    __INTLIFY_JIT_COMPILATION__: true,
    __INTLIFY_DROP_MESSAGE_COMPILER__: false,
    __INTLIFY_PROD_DEVTOOLS__: false,
  },
  css: { postcss: { plugins: [remPlugin()] } },
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  // Two pages: the app, and the two small windows the desktop app has (features/board/window).
  build: { rollupOptions: { input: ['index.html', 'board.html'] } },
  server: {
    port: 5173,
    proxy: { '/api': { target: apiTarget, changeOrigin: false } },
    // Bind mounts on Docker Desktop can coalesce file events; compose.dev.yaml turns polling on.
    watch: process.env.THINGPRISM_WATCH_POLLING ? { usePolling: true, interval: 300 } : undefined,
  },
  test: { environment: 'jsdom', setupFiles: ['./src/app/testSetup.ts'] },
})
