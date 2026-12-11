import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

const apiTarget = process.env.THINGPRISM_API_URL ?? 'http://127.0.0.1:8736'
// The version this bundle is built as (package.json follows /VERSION). Pages compare it with the
// X-ThingPrism-Version header of API responses to notice that the server was updated.
const version: string = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')).version

export default defineConfig({
  plugins: [vue()],
  define: { __THINGPRISM_VERSION__: JSON.stringify(version) },
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    proxy: { '/api': { target: apiTarget, changeOrigin: false } },
    // Bind mounts on Docker Desktop can coalesce file events; compose.dev.yaml turns polling on.
    watch: process.env.THINGPRISM_WATCH_POLLING ? { usePolling: true, interval: 300 } : undefined,
  },
  test: { environment: 'jsdom' },
})
