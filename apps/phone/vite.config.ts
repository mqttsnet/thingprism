import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

/**
 * The phone app, served by the ThingPrism server at /m/. It is built into the web app's dist (m/),
 * so everything that ships the web UI (the Docker image, the desktop sidecar) ships it too; build
 * the web app first (`pnpm --filter @thingprism/phone... build` does). `@/` is the web app's src:
 * the phone app uses its API client, generated types and data modules instead of copies.
 */
const apiTarget = process.env.THINGPRISM_API_URL ?? 'http://127.0.0.1:8736'
const version: string = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')).version

export default defineConfig({
  base: '/m/',
  plugins: [vue()],
  define: {
    __THINGPRISM_VERSION__: JSON.stringify(version),
    __VUE_I18N_FULL_INSTALL__: true,
    __VUE_I18N_LEGACY_API__: false,
    __INTLIFY_JIT_COMPILATION__: true,
    __INTLIFY_DROP_MESSAGE_COMPILER__: false,
    __INTLIFY_PROD_DEVTOOLS__: false,
  },
  resolve: {
    alias: {
      '@phone': fileURLToPath(new URL('./src', import.meta.url)),
      '@': fileURLToPath(new URL('../web/src', import.meta.url)),
    },
    // Modules of the web app import these too: one copy each, from this package.
    dedupe: [
      'vue',
      'vue-router',
      'pinia',
      'vue-i18n',
      '@tanstack/vue-query',
      'openapi-fetch',
      '@tabler/icons-vue',
      '@tiptap/vue-3',
      '@tiptap/pm',
      '@tiptap/starter-kit',
      '@tiptap/extensions',
    ],
  },
  build: {
    outDir: fileURLToPath(new URL('../web/dist/m', import.meta.url)),
    emptyOutDir: true,
    chunkSizeWarningLimit: 1600,
  },
  server: {
    port: 5174,
    proxy: { '/api': { target: apiTarget, changeOrigin: false } },
    watch: process.env.THINGPRISM_WATCH_POLLING ? { usePolling: true, interval: 300 } : undefined,
  },
  test: { environment: 'jsdom' },
})
