import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

const apiTarget = process.env.THINGPRISM_API_URL ?? 'http://127.0.0.1:8736'

export default defineConfig({
  plugins: [vue()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    proxy: { '/api': { target: apiTarget, changeOrigin: false } },
    // Bind mounts on Docker Desktop can coalesce file events; compose.dev.yaml turns polling on.
    watch: process.env.THINGPRISM_WATCH_POLLING ? { usePolling: true, interval: 300 } : undefined,
  },
  test: { environment: 'jsdom' },
})
