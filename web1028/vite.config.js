import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath } from 'node:url'
import { createAuth } from './server/auth.mjs'
import { handleBackendHealth, handleBackendResources } from './server/backend.mjs'

export default defineConfig({
  plugins: [vue(), {
    name: 'local-login-service',
    apply: 'serve',
    async configureServer(server) {
      const auth = await createAuth({ file: fileURLToPath(new URL('./.runtime/auth/users.json', import.meta.url)) })
      server.middlewares.use((req, res, next) => {
        ;(async () => {
          if (await auth.handle(req, res)) return
          if (await handleBackendHealth(req, res)) return
          if (await handleBackendResources(req, res)) return
          next()
        })().catch(next)
      })
    },
  }],
  server: {
    port: 5188,
    strictPort: true,
    fs: { deny: ['.env', '.env.*', '**/.git/**', '**/.runtime/**', '**/_backup/**', '**/server/**', '**/tests/**'] }
  },
  // Only the public frontend is served; account storage is outside web/.
  preview: { port: 5189 }
})
