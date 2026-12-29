import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [tailwindcss()],
  base: '/static/',
  server: {
    proxy: {
      '^/(dashboard-data|market-data|monitor-status|transactions|simulation|risk-quote|docs|openapi.json)':
        'http://127.0.0.1:8000',
    },
  },
  build: {
    outDir: '../src/api/static',
    emptyOutDir: false,
    rollupOptions: { output: { entryFileNames: 'dashboard.js', assetFileNames: 'dashboard.[ext]' } },
  },
})
