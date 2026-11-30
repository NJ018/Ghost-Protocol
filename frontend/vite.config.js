import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development, Vite forwards API, admin and admin static requests to Django,
// so the browser only ever talks to localhost:5173. One origin means session and
// CSRF cookies work without any CORS setup (docs/auth.md).
//
// API_PROXY_TARGET lets Docker Compose point the proxy at the backend container.
// The Host header is passed through unchanged (no changeOrigin), so Django sees
// "localhost:5173", which ALLOWED_HOSTS accepts.
const apiTarget = process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': apiTarget,
      '/admin': apiTarget,
      '/static': apiTarget,
    },
  },
})
