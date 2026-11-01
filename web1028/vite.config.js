import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1', port: 5188, strictPort: true,
    // Development transport only; all API and authentication rules live in Python.
    proxy: {
      '/api': {
        target: process.env.BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: false, timeout: 600000, proxyTimeout: 600000,
      },
    },
    fs: { deny: ['.env', '.env.*', '**/.git/**', '**/.runtime/**', '**/_backup/**', '**/tests/**'] },
  },
})
